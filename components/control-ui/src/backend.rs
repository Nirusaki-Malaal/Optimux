use async_channel::Sender;
use serde::{Deserialize, Serialize};
use std::{
    io::{BufRead, BufReader},
    os::unix::process::CommandExt,
    process::{Command, Stdio},
    thread,
    time::{Duration, Instant},
};

const READ_TIMEOUT: Duration = Duration::from_secs(8);

fn bounded_output(
    command: &mut Command,
    timeout: Duration,
) -> Result<std::process::Output, String> {
    use std::io::Read;
    command
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .process_group(0);
    let mut child = command.spawn().map_err(|e| e.to_string())?;
    let pid = child.id();
    let mut stdout = child.stdout.take().ok_or("Missing backend stdout")?;
    let mut stderr = child.stderr.take().ok_or("Missing backend stderr")?;
    let (tx, rx) = std::sync::mpsc::channel();
    let out_tx = tx.clone();
    thread::spawn(move || {
        let mut data = Vec::new();
        let result = stdout.by_ref().take(1024 * 1024).read_to_end(&mut data);
        let _ = out_tx.send((true, result.map(|_| data)));
    });
    thread::spawn(move || {
        let mut data = Vec::new();
        let result = stderr.by_ref().take(1024 * 1024).read_to_end(&mut data);
        let _ = tx.send((false, result.map(|_| data)));
    });
    let deadline = Instant::now() + timeout;
    let mut status = None;
    let mut out = None;
    let mut err = None;
    loop {
        while let Ok((is_stdout, result)) = rx.try_recv() {
            let data = result.map_err(|e| e.to_string())?;
            if is_stdout {
                out = Some(data);
            } else {
                err = Some(data);
            }
        }
        if status.is_none() && out.is_some() && err.is_some() {
            status = child.try_wait().map_err(|e| e.to_string())?;
        }
        if status.is_some() && out.is_some() && err.is_some() {
            return Ok(std::process::Output {
                status: status.unwrap(),
                stdout: out.unwrap(),
                stderr: err.unwrap(),
            });
        }
        if Instant::now() >= deadline {
            // This runner is only for queries/configuration, never the handoff actor.
            unsafe {
                libc::kill(-(pid as i32), libc::SIGKILL);
            }
            thread::spawn(move || {
                let _ = child.wait();
            });
            return Err("Backend response timed out. Retrying; no GPU switch was canceled.".into());
        }
        thread::sleep(Duration::from_millis(10));
    }
}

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
    pub switch_in_progress: bool,
}
#[derive(Debug)]
#[allow(clippy::large_enum_variant)]
pub enum Event {
    Policy(Result<PolicyStatus, String>),
    PolicyUpdated(Result<PolicyStatus, String>),
    Status(Result<Status, String>),
    Log(String),
    Finished(bool, String),
    Delayed(String),
}
pub fn read_status() -> Result<Status, String> {
    let output = bounded_output(
        Command::new("python3")
            .arg(installed_script("backend_cli.py")?)
            .arg("status"),
        READ_TIMEOUT,
    )?;
    if !output.status.success() {
        return Err(String::from_utf8_lossy(&output.stderr).trim().into());
    }
    serde_json::from_slice(&output.stdout).map_err(|e| e.to_string())
}
#[derive(Debug, PartialEq, Eq)]
pub enum DisplayHealth {
    Connecting,
    Disconnected,
    SwitchBlocked,
    Ready,
}
pub fn display_health(status: Option<&Status>, connection_error: Option<&str>) -> DisplayHealth {
    if connection_error.is_some() {
        DisplayHealth::Disconnected
    } else if let Some(status) = status {
        if status.error.is_some() { DisplayHealth::SwitchBlocked } else { DisplayHealth::Ready }
    } else {
        DisplayHealth::Connecting
    }
}
pub fn can_switch(status: &Status, target: &str) -> bool {
    !status.switch_in_progress
        && status.route != target
        && status.error.is_none()
        && status.available_targets.iter().any(|id| id == target)
        && (status.phase == "idle" || status.phase == "unbound")
}
fn wait_for_handoff(
    child: &mut std::process::Child,
    sender: &Sender<Event>,
    warn_after: Duration,
) -> Result<std::process::ExitStatus, String> {
    let started = Instant::now();
    let mut warned = false;
    loop {
        if let Some(status) = child.try_wait().map_err(|e| e.to_string())? {
            return Ok(status);
        }
        if !warned && started.elapsed() >= warn_after {
            warned = true;
            let _ = sender.send_blocking(Event::Delayed(
                "The handoff is taking longer than expected. Its actor is still running; do not start another switch.".into()));
        }
        thread::sleep(Duration::from_millis(20));
    }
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
                let _ = tx.send_blocking(Event::Log(line));
            }
        });
        let tx = sender.clone();
        let errors = thread::spawn(move || {
            for line in BufReader::new(err).lines().map_while(Result::ok) {
                let _ = tx.send_blocking(Event::Log(line));
            }
        });
        // Closing the UI must not interrupt the handoff.
        let exit = wait_for_handoff(&mut child, &sender, Duration::from_secs(45))?;
        // A descendant holding a pipe must not prevent completion from reaching the UI.
        if reader.is_finished() {
            let _ = reader.join();
        }
        if errors.is_finished() {
            let _ = errors.join();
        }
        let after = read_status()?;
        Ok((
            exit.success() && after.route == target,
            if exit.success() && after.route == target {
                "Route changed. Check the panel image and input.".into()
            } else if exit.code() == Some(2) && after.phase == "idle" {
                format!("Switch failed; the original {} route was restored.", after.gpu)
            } else {
                "Switch did not complete. See the activity details.".into()
            },
        ))
    })();
    let (ok, message) = result.unwrap_or_else(|error| (false, error));
    let _ = sender.send_blocking(Event::Finished(ok, message));
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn auto_reports_target_and_wait_without_claiming_a_preview_is_switching() {
        let mut policy = PolicyStatus {
            mode: "auto".into(), state: "qualifying".into(), rollout: "live".into(),
            current_route: "nvidia".into(), desired_route: Some("intel".into()),
            countdown_seconds: Some(42.2), ..Default::default()
        };
        assert_eq!(policy_transition_label(&policy, None), "NVIDIA → Intel in 43s");
        policy.rollout = "observe".into();
        assert_eq!(policy_transition_label(&policy, None), "Preview: NVIDIA → Intel in 43s");
        policy.rollout = "live".into();
        policy.busy = true;
        assert_eq!(policy_transition_label(&policy, None), "Switching NVIDIA → Intel");
        policy.busy = false;
        policy.state = "inhibited".into();
        assert_eq!(policy_transition_label(&policy, None), "Using NVIDIA");
        policy.state = "refreshing".into();
        assert_eq!(policy_transition_label(&policy, None), "Checking workloads on NVIDIA");
    }
    #[test]
    fn auto_transition_uses_hardware_labels_and_actual_current_route() {
        let policy = PolicyStatus {
            state: "qualifying".into(), rollout: "live".into(),
            desired_route: Some("igpu".into()), countdown_seconds: Some(15.),
            ..Default::default()
        };
        let display = Status {
            route: "dgpu".into(), integrated_id: "igpu".into(), integrated_name: "AMD".into(),
            discrete_id: "dgpu".into(), discrete_name: "RTX 4050".into(), ..Default::default()
        };
        assert_eq!(policy_transition_label(&policy, Some(&display)), "RTX 4050 → AMD in 15s");
    }
    #[test]
    fn handoff_error_does_not_masquerade_as_a_connection_failure() {
        let status = Status { error: Some("kernel recovered to intel after error -19".into()), ..Default::default() };
        assert_eq!(display_health(Some(&status), None), DisplayHealth::SwitchBlocked);
        assert_eq!(display_health(Some(&status), Some("IPC timed out")), DisplayHealth::Disconnected);
        assert_eq!(display_health(None, None), DisplayHealth::Connecting);
        assert_eq!(display_health(Some(&Status::default()), None), DisplayHealth::Ready);
    }
    #[test]
    fn backend_query_timeout_is_bounded() {
        let started = Instant::now();
        let result = bounded_output(
            Command::new("sh").args(["-c", "sleep 10"]),
            Duration::from_millis(100),
        );
        assert!(result.unwrap_err().contains("timed out"));
        assert!(started.elapsed() < Duration::from_secs(2));
    }
    #[test]
    fn inherited_query_pipe_does_not_block_after_parent_exit() {
        let started = Instant::now();
        let result = bounded_output(
            Command::new("sh").args(["-c", "sleep 10 & exit 0"]),
            Duration::from_millis(100),
        );
        assert!(result.unwrap_err().contains("timed out"));
        assert!(started.elapsed() < Duration::from_secs(2));
    }
    #[test]
    fn completed_query_preserves_output_and_exit_status() {
        let result = bounded_output(
            Command::new("sh").args(["-c", "printf ok; printf detail >&2; exit 3"]),
            Duration::from_secs(1),
        )
        .unwrap();
        assert_eq!(result.stdout, b"ok");
        assert_eq!(result.stderr, b"detail");
        assert_eq!(result.status.code(), Some(3));
    }
    #[test]
    fn slow_handoff_warns_without_terminating_actor() {
        let (sender, receiver) = async_channel::unbounded();
        let mut child = Command::new("sh")
            .args(["-c", "sleep 0.15; exit 0"])
            .spawn()
            .unwrap();
        let status = wait_for_handoff(&mut child, &sender, Duration::from_millis(30)).unwrap();
        assert!(status.success());
        assert!(matches!(receiver.try_recv(), Ok(Event::Delayed(_))));
    }
    #[test]
    fn active_actor_blocks_a_second_switch_even_when_coordinator_is_idle() {
        let status = Status {
            route: "intel".into(),
            phase: "idle".into(),
            available_targets: vec!["nvidia".into()],
            switch_in_progress: true,
            ..Default::default()
        };
        assert!(!can_switch(&status, "nvidia"));
    }
    #[test]
    fn manual_controls_require_confirmed_manual_mode() {
        let mut policy = PolicyStatus {
            mode: "auto".into(),
            ..Default::default()
        };
        assert!(!manual_controls_enabled(Some(&policy), false));
        policy.mode = "manual".into();
        assert!(manual_controls_enabled(Some(&policy), false));
        assert!(!manual_controls_enabled(Some(&policy), true));
        policy.busy = true;
        assert!(!manual_controls_enabled(Some(&policy), false));
        assert!(!manual_controls_enabled(None, false));
    }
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
    pub current_route: String,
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
pub fn manual_controls_enabled(policy: Option<&PolicyStatus>, pending: bool) -> bool {
    !pending && policy.is_some_and(|p| p.mode == "manual" && !p.busy)
}

pub fn policy_transition_label(policy: &PolicyStatus, display: Option<&Status>) -> String {
    let current_id = if policy.current_route.is_empty() {
        display.map(|s| s.route.as_str()).unwrap_or("")
    } else {
        &policy.current_route
    };
    let label = |route: &str| -> String {
        if let Some(s) = display {
            if route == s.integrated_id && !s.integrated_name.is_empty() {
                return s.integrated_name.clone();
            }
            if route == s.discrete_id && !s.discrete_name.is_empty() {
                return s.discrete_name.clone();
            }
        }
        match route {
            "intel" => "Intel".into(),
            "nvidia" => "NVIDIA".into(),
            "" | "unknown" => "GPU pending".into(),
            other => other.into(),
        }
    };
    let current = label(current_id);
    if policy.state == "refreshing" {
        return format!("Checking workloads on {current}");
    }
    if let Some(target) = policy.desired_route.as_deref().filter(|target| {
        !target.is_empty() && *target != current_id
            && matches!(policy.state.as_str(), "qualifying" | "ready" | "switching")
    }) {
        let route = format!("{current} → {}", label(target));
        let countdown = policy.countdown_seconds.filter(|n| n.is_finite() && *n > 0.)
            .map(|n| format!(" in {:.0}s", n.ceil())).unwrap_or_default();
        if policy.rollout != "live" {
            return format!("Preview: {route}{countdown}");
        }
        if policy.busy || policy.state == "switching" {
            return format!("Switching {route}");
        }
        return format!("{route}{countdown}");
    }
    format!("Using {current}")
}

pub fn policy_command(args: &[&str]) -> Result<PolicyStatus, String> {
    if !matches!(
        args.first().copied(),
        Some("status" | "mode" | "rule" | "observe" | "reset")
    ) {
        return Err("Unsupported UI policy command".into());
    }
    let output = bounded_output(
        Command::new("python3")
            .arg(installed_script("service.py")?)
            .args(args),
        READ_TIMEOUT,
    )?;
    if !output.status.success() {
        return Err(String::from_utf8_lossy(&output.stderr).trim().to_owned());
    }
    serde_json::from_slice(&output.stdout).map_err(|e| e.to_string())
}
