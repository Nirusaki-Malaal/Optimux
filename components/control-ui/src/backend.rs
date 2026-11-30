use serde::{Deserialize, Serialize};
use std::{
    io::{BufRead, BufReader},
    process::{Command, Stdio},
    sync::mpsc::Sender,
    thread,
};

fn installed_script(name: &str) -> Result<std::path::PathBuf, String> {
    let key = if name == "service.py" {
        "OPTIMUS_POLICY_SERVICE"
    } else {
        "OPTIMUS_BACKEND_CLI"
    };
    if let Some(path) = std::env::var_os(key) {
        return Ok(path.into());
    }
    std::env::current_exe()
        .map_err(|e| e.to_string())?
        .parent()
        .and_then(|p| p.parent())
        .map(|root| root.join("policy").join(name))
        .ok_or_else(|| "Cannot locate the installed session service".into())
}
#[derive(Clone, Default, Debug, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct Status {
    pub route: String,
    pub phase: String,
    pub gpu: String,
    pub output: String,
    pub refresh: String,
    pub scale: String,
    pub resolution: String,
    pub native: bool,
    pub error: Option<String>,
    pub integrated_id: String,
    pub discrete_id: String,
    pub integrated_name: String,
    pub discrete_name: String,
    pub available_targets: Vec<String>,
    pub limitation: Option<String>,
}
#[derive(Debug)]
#[allow(clippy::large_enum_variant)]
pub enum Event {
    Policy(Result<PolicyStatus, String>),
    PolicyUpdated(Result<PolicyStatus, String>),
    Status(Result<Status, String>),
    Log(String),
    Finished(bool, String),
}
pub fn read_status() -> Result<Status, String> {
    let output = Command::new("python3")
        .arg(installed_script("backend_cli.py")?)
        .arg("status")
        .output()
        .map_err(|e| e.to_string())?;
    if !output.status.success() {
        return Err(String::from_utf8_lossy(&output.stderr).trim().into());
    }
    serde_json::from_slice(&output.stdout).map_err(|e| e.to_string())
}
pub fn can_switch(status: &Status, target: &str) -> bool {
    status.route != target
        && status.error.is_none()
        && status.available_targets.iter().any(|id| id == target)
        && (status.phase == "idle" || status.phase == "unbound")
}
pub fn switch(target: &str, sender: Sender<Event>) {
    let result = (|| -> Result<(bool, String), String> {
        // Pause Auto before a manual request.
        if policy_command(&["mode", "manual"])?.busy {
            return Err("An automatic handoff is still settling. Manual mode is selected; wait before switching.".into());
        }
        let status = read_status()?;
        if !can_switch(&status, target) {
            return Err(
                "Switch unavailable in the current panel state. Refresh the status.".into(),
            );
        }
        let mut child = Command::new("python3")
            .arg(installed_script("backend_cli.py")?)
            .arg("switch")
            .arg(target)
            .stdin(Stdio::null())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped())
            .spawn()
            .map_err(|e| e.to_string())?;
        let out = child.stdout.take().unwrap();
        let err = child.stderr.take().unwrap();
        let tx = sender.clone();
        let reader = thread::spawn(move || {
            for line in BufReader::new(out).lines().map_while(Result::ok) {
                let _ = tx.send(Event::Log(line));
            }
        });
        let tx = sender.clone();
        let errors = thread::spawn(move || {
            for line in BufReader::new(err).lines().map_while(Result::ok) {
                let _ = tx.send(Event::Log(line));
            }
        });
        // Closing the UI must not interrupt the handoff.
        let exit = child.wait().map_err(|e| e.to_string())?;
        let _ = reader.join();
        let _ = errors.join();
        let after = read_status()?;
        Ok((
            exit.success() && after.route == target,
            if exit.success() && after.route == target {
                "Route changed. Check the panel image and input.".into()
            } else {
                "Switch did not complete. See the activity details.".into()
            },
        ))
    })();
    let (ok, message) = result.unwrap_or_else(|error| (false, error));
    let _ = sender.send(Event::Finished(ok, message));
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn gating_never_allows_unsettled_or_unsupported_bootstrap() {
        let mut s = Status {
            route: "nvidia".into(),
            phase: "unbound".into(),
            ..Default::default()
        };
        assert!(!can_switch(&s, "intel"));
        s.phase = "idle".into();
        s.available_targets = vec!["intel".into()];
        assert!(can_switch(&s, "intel"));
        assert!(!can_switch(&s, "nvidia"));
        for phase in [
            "held",
            "awaiting-visible-frame-confirmation",
            "switching",
            "unknown",
        ] {
            s.phase = phase.into();
            assert!(!can_switch(&s, "intel"));
        }
        s.route = "intel".into();
        s.phase = "unbound".into();
        s.available_targets = vec!["nvidia".into()];
        assert!(can_switch(&s, "nvidia"));
        s.error = Some("failed".into());
        assert!(!can_switch(&s, "nvidia"));
    }
}

#[derive(Clone, Default, Debug, PartialEq, Deserialize)]
#[serde(default)]
pub struct PolicyStatus {
    pub mode: String,
    pub busy: bool,
    pub rollout: String,
    pub state: String,
    pub reason: String,
    pub desired_route: Option<String>,
    pub countdown_seconds: Option<f64>,
    pub rule_count: usize,
    pub rules: Vec<AppRule>,
    pub available_apps: Vec<String>,
    pub applications: Vec<DemandApp>,
}
#[derive(Clone, Default, Debug, PartialEq, Deserialize)]
#[serde(default)]
pub struct AppRule {
    pub app_id: String,
    pub enabled: bool,
}
#[derive(Clone, Default, Debug, PartialEq, Deserialize)]
#[serde(default)]
pub struct DemandApp {
    pub app_id: String,
    pub renderer_verified: bool,
}
pub fn policy_command(args: &[&str]) -> Result<PolicyStatus, String> {
    let output = Command::new("python3")
        .arg(installed_script("service.py")?)
        .args(args)
        .output()
        .map_err(|e| e.to_string())?;
    if !output.status.success() {
        return Err(String::from_utf8_lossy(&output.stderr).trim().to_owned());
    }
    serde_json::from_slice(&output.stdout).map_err(|e| e.to_string())
}
