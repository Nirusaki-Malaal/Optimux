mod backend;
use backend::{Event, PolicyStatus, Status};
use gpui::{
    App, Application, Bounds, Context, FontWeight, SharedString, TitlebarOptions, Window,
    WindowBounds, WindowOptions, div, prelude::*, px, rgb,
};
use std::{
    collections::VecDeque,
    sync::{
        Arc,
        atomic::{AtomicBool, Ordering},
    },
    time::Duration,
};

const GREEN: u32 = 0x9bea31;
const BG: u32 = 0x10120f;
const CARD: u32 = 0x191c17;
const MUTED: u32 = 0x909889;
struct Control {
    status: Option<Status>,
    error: Option<String>,
    busy: bool,
    delayed: bool,
    pending_since: Option<std::time::Instant>,
    logs: VecDeque<String>,
    message: String,
    sender: async_channel::Sender<Event>,
    stop: Arc<AtomicBool>,
    details: bool,
    policy: Option<PolicyStatus>,
    policy_busy: bool,
    show_rules: bool,
}
impl Drop for Control {
    fn drop(&mut self) {
        self.stop.store(true, Ordering::Relaxed);
    }
}
fn label(text: impl Into<SharedString>) -> gpui::Div {
    div()
        .text_size(px(11.))
        .text_color(rgb(MUTED))
        .child(text.into())
}
fn chip(text: &str, color: u32) -> gpui::Div {
    div()
        .px_3()
        .py_1()
        .rounded_full()
        .bg(rgb(0x252b20))
        .text_size(px(10.))
        .font_weight(FontWeight::SEMIBOLD)
        .text_color(rgb(color))
        .child(text.to_string())
}
impl Control {
    fn new(window: &mut Window, cx: &mut Context<Self>) -> Self {
        let (sender, receiver) = async_channel::unbounded();
        let stop = Arc::new(AtomicBool::new(false));
        for policy in [false, true] {
            let tx = sender.clone();
            let stopping = stop.clone();
            std::thread::spawn(move || {
                while !stopping.load(Ordering::Relaxed) {
                    let event = if policy {
                        Event::Policy(backend::policy_command(&["status"]))
                    } else {
                        Event::Status(backend::read_status())
                    };
                    if tx.send_blocking(event).is_err() {
                        break;
                    }
                    std::thread::sleep(Duration::from_millis(1500));
                }
            });
        }
        let window_handle = window.window_handle();
        cx.spawn(async move |view, cx| {
            while let Ok(event) = receiver.recv().await {
                let updated = view
                    .update(cx, |this, cx| {
                        let mut changed = false;
                        for event in std::iter::once(event).chain(std::iter::from_fn(|| receiver.try_recv().ok())) {
                            if matches!(&event, Event::PolicyUpdated(_)) {
                                this.policy_busy = false;
                                changed = true;
                            }
                            match event {
                                Event::Policy(result) | Event::PolicyUpdated(result) => {
                                    match result {
                                        Ok(policy) => {
                                            if this.policy.is_none() && !this.busy && this.message.starts_with("Auto service:") {
                                                this.message = "Policy service reconnected.".into();
                                            }
                                            if this.policy.as_ref() != Some(&policy) {
                                                changed = true;
                                                this.policy = Some(policy);
                                            }
                                        }
                                        Err(error) => {
                                            changed = true;
                                            this.policy = None;
                                            this.message = format!("Auto service: {error}");
                                        }
                                    }
                                }
                                Event::Status(Ok(status)) => {
                                    if status.switch_in_progress {
                                        let since = this.pending_since.get_or_insert_with(std::time::Instant::now);
                                        if since.elapsed() >= Duration::from_secs(45) {
                                            this.delayed = true;
                                            this.message = "The active switch helper has not finished. Waiting without submitting another handoff.".into();
                                            changed = true;
                                        }
                                    } else {
                                        let was_pending = this.pending_since.take().is_some();
                                        if !this.busy {
                                            this.delayed = false;
                                            if was_pending && this.message.starts_with("The active switch helper") {
                                                this.message = status.error.clone().unwrap_or_else(|| "Switch helper exited; display status refreshed.".into());
                                            }
                                        }
                                    }
                                    if this.status.as_ref() != Some(&status)
                                        || this.error.is_some()
                                    {
                                        changed = true;
                                        this.error = None;
                                        this.status = Some(status);
                                    }
                                }
                                Event::Status(Err(error)) => {
                                    if this.error.as_ref() != Some(&error) {
                                        changed = true;
                                        this.error = Some(error);
                                    }
                                }
                                Event::Log(line) => {
                                    changed = true;
                                    if this.logs.len() == 80 {
                                        this.logs.pop_front();
                                    }
                                    this.logs.push_back(line);
                                }
                                Event::Delayed(message) => {
                                    changed = true;
                                    this.delayed = true;
                                    this.message = message;
                                    this.details = true;
                                }
                                Event::Finished(ok, message) => {
                                    changed = true;
                                    this.busy = false;
                                    this.delayed = false;
                                    this.message = message;
                                    if !ok {
                                        this.details = true;
                                    }
                                }
                            }
                        }
                        if changed { cx.notify(); }
                        changed
                    });
                match updated {
                    Ok(true) => { let _ = window_handle.update(cx, |_, window, _| window.refresh()); }
                    Ok(false) => {}
                    Err(_) => break,
                }
            }
        })
        .detach();
        Self {
            status: None,
            error: None,
            busy: false,
            delayed: false,
            pending_since: None,
            logs: VecDeque::new(),
            message: "Select a display GPU.".into(),
            sender,
            stop,
            details: false,
            policy: None,
            policy_busy: false,
            show_rules: false,
        }
    }
    fn policy_action(&mut self, args: Vec<String>, cx: &mut Context<Self>) {
        if self.policy_busy || self.busy {
            return;
        }
        self.policy_busy = true;
        let sender = self.sender.clone();
        std::thread::spawn(move || {
            let refs = args.iter().map(String::as_str).collect::<Vec<_>>();
            let _ = sender.send_blocking(Event::PolicyUpdated(backend::policy_command(&refs)));
        });
        cx.notify();
    }
    fn mode_button(
        &self,
        mode: &'static str,
        title: &str,
        cx: &mut Context<Self>,
    ) -> impl IntoElement {
        let selected = self.policy.as_ref().is_some_and(|p| p.mode == mode);
        div()
            .id(mode)
            .px_4()
            .py_2()
            .rounded_lg()
            .text_size(px(12.))
            .bg(rgb(if selected { 0x334522 } else { CARD }))
            .text_color(rgb(if selected { GREEN } else { MUTED }))
            .child(title.to_string())
            .when(!self.busy && !self.policy_busy, |el| {
                el.cursor_pointer()
                    .on_click(cx.listener(move |this, _, _, cx| {
                        this.policy_action(vec!["mode".into(), mode.into()], cx)
                    }))
            })
    }
    fn policy_panel(&self, cx: &mut Context<Self>) -> impl IntoElement {
        div()
            .p_4()
            .rounded_lg()
            .border_1()
            .border_color(rgb(0x343e2a))
            .bg(rgb(0x171e13))
            .child(
                div()
                    .flex()
                    .justify_between()
                    .items_center()
                    .child(
                        div()
                            .flex()
                            .gap_2()
                            .child(self.mode_button("manual", "Manual", cx))
                            .child(self.mode_button("auto", "Auto", cx)),
                    )
                    .child(chip(
                        if self.policy.as_ref().is_some_and(|p| p.mode == "auto") {
                            if self.policy.as_ref().is_some_and(|p| p.rollout == "live") {
                                "Auto on"
                            } else {
                                "Preview"
                            }
                        } else {
                            "Manual"
                        },
                        GREEN,
                    )),
            )
            .child(
                div()
                    .mt_3()
                    .text_size(px(12.))
                    .text_color(rgb(MUTED))
                    .child(
                        self.policy
                            .as_ref()
                            .map(|p| {
                                if p.mode == "auto" {
                                    format!(
                                        "{}{}",
                                        p.reason,
                                        p.countdown_seconds
                                            .map(|n| format!(" · {:.0}s", n))
                                            .unwrap_or_default()
                                    )
                                } else {
                                    "Choose a GPU, or let Auto switch by workload.".into()
                                }
                            })
                            .unwrap_or("Connecting…".into()),
                    ),
            )
            .when(
                self.policy
                    .as_ref()
                    .is_some_and(|p| p.mode == "auto" && p.rollout != "live"),
                |el| {
                    el.child(
                        div()
                            .mt_2()
                            .text_size(px(11.))
                            .text_color(rgb(0xc8d8bb))
                            .child("Auto is previewing decisions. Switching is off."),
                    )
                },
            )
            .child(
                div()
                    .id("rules-toggle")
                    .mt_2()
                    .cursor_pointer()
                    .text_size(px(11.))
                    .text_color(rgb(GREEN))
                    .child(format!(
                        "Apps ({}) {}",
                        self.policy.as_ref().map(|p| p.rules.len()).unwrap_or(0),
                        if self.show_rules { "↑" } else { "↓" }
                    ))
                    .on_click(cx.listener(|this, _, _, cx| {
                        this.show_rules = !this.show_rules;
                        cx.notify();
                    })),
            )
            .when(self.show_rules, |el| {
                el.child(
                    div().mt_3().flex().flex_wrap().gap_2().children(
                        self.policy
                            .as_ref()
                            .map(|p| {
                                p.available_apps
                                    .iter()
                                    .take(8)
                                    .enumerate()
                                    .map(|(index, app)| {
                                        let enabled =
                                            p.rules.iter().any(|r| r.app_id == *app && r.enabled);
                                        let app = app.clone();
                                        div()
                                            .id(("rule", index))
                                            .px_3()
                                            .py_2()
                                            .rounded_lg()
                                            .bg(rgb(if enabled { 0x334522 } else { 0x282d23 }))
                                            .cursor_pointer()
                                            .text_size(px(11.))
                                            .child(format!(
                                                "{} {}",
                                                if enabled { "✓" } else { "+" },
                                                app
                                            ))
                                            .on_click(cx.listener(move |this, _, _, cx| {
                                                let mut args = vec!["rule".into(), app.clone()];
                                                if enabled {
                                                    args.push("--remove".into());
                                                }
                                                this.policy_action(args, cx);
                                            }))
                                    })
                                    .collect::<Vec<_>>()
                            })
                            .unwrap_or_default(),
                    ),
                )
            })
    }
    fn choose(&mut self, target: &str, cx: &mut Context<Self>) {
        if self.busy
            || !backend::manual_controls_enabled(self.policy.as_ref(), self.policy_busy)
            || self.error.is_some()
            || !self
                .status
                .as_ref()
                .is_some_and(|s| backend::can_switch(s, target))
        {
            return;
        }
        self.busy = true;
        self.delayed = false;
        self.logs.clear();
        let name = self
            .status
            .as_ref()
            .map(|s| {
                if target == s.integrated_id {
                    s.integrated_name.as_str()
                } else {
                    s.discrete_name.as_str()
                }
            })
            .unwrap_or("GPU");
        self.message = format!("Switching to {name}. The display may briefly go dark.");
        let target = target.to_string();
        let sender = self.sender.clone();
        std::thread::spawn(move || backend::switch(&target, sender));
        cx.notify();
    }
    fn gpu_card(
        &self,
        target: String,
        title: &str,
        subtitle: &str,
        index: &str,
        cx: &mut Context<Self>,
    ) -> impl IntoElement {
        let active = self.status.as_ref().is_some_and(|s| s.route == target);
        let automatic = self.policy.as_ref().is_some_and(|p| p.mode == "auto");
        let available = !self.busy
            && backend::manual_controls_enabled(self.policy.as_ref(), self.policy_busy)
            && self.error.is_none()
            && self
                .status
                .as_ref()
                .is_some_and(|s| backend::can_switch(s, &target));
        div()
            .id(SharedString::from(target.clone()))
            .flex_1()
            .p_5()
            .rounded_xl()
            .border_1()
            .border_color(rgb(if active { GREEN } else { 0x343a2f }))
            .bg(rgb(if active { 0x212b16 } else { CARD }))
            .child(
                div()
                    .flex()
                    .justify_between()
                    .items_center()
                    .child(label(index.to_string()))
                    .child(chip(
                        if active {
                            "In use"
                        } else if automatic {
                            "Standby"
                        } else {
                            "Available"
                        },
                        if active { GREEN } else { MUTED },
                    )),
            )
            .child(
                div()
                    .mt_5()
                    .text_size(px(24.))
                    .font_weight(FontWeight::SEMIBOLD)
                    .child(title.to_string()),
            )
            .child(
                div()
                    .mt_1()
                    .text_sm()
                    .text_color(rgb(MUTED))
                    .child(subtitle.to_string()),
            )
            .child(
                div()
                    .mt_5()
                    .text_size(px(12.))
                    .text_color(rgb(if available { GREEN } else { MUTED }))
                    .child(if active {
                        "In use"
                    } else if automatic {
                        "Managed by Auto mode"
                    } else if self.busy {
                        "Switch in progress"
                    } else if available {
                        "Switch to this GPU"
                    } else {
                        "Switch unavailable"
                    }),
            )
            .when(available, |el| {
                el.cursor_pointer()
                    .hover(|s| s.bg(rgb(0x2b3421)))
                    .on_click(cx.listener(move |this, _, _, cx| this.choose(&target, cx)))
            })
    }
    fn metric(&self, title: &str, value: &str, sub: &str) -> impl IntoElement {
        div()
            .flex_1()
            .p_4()
            .rounded_lg()
            .bg(rgb(CARD))
            .child(label(title.to_string()))
            .child(
                div()
                    .mt_2()
                    .text_size(px(23.))
                    .font_weight(FontWeight::MEDIUM)
                    .child(value.to_string()),
            )
            .child(
                div()
                    .mt_1()
                    .text_size(px(11.))
                    .text_color(rgb(MUTED))
                    .child(sub.to_string()),
            )
    }
}
impl Render for Control {
    fn render(&mut self, _window: &mut Window, cx: &mut Context<Self>) -> impl IntoElement {
        let s = self.status.clone().unwrap_or_default();
        let health = backend::display_health(self.status.as_ref(), self.error.as_deref());
        let headline = if self.delayed {
            "Switch needs attention".to_string()
        } else if self.busy || s.switch_in_progress {
            "Switching GPU…".to_string()
        } else if s.phase == "held" {
            "Handoff needs recovery".to_string()
        } else if health == backend::DisplayHealth::Disconnected {
            "Connection unavailable".to_string()
        } else if health == backend::DisplayHealth::SwitchBlocked {
            "GPU switching unavailable".to_string()
        } else if self.status.is_none() {
            "Connecting…".to_string()
        } else {
            format!(
                "Using {}",
                if s.route == s.integrated_id {
                    &s.integrated_name
                } else {
                    &s.discrete_name
                }
            )
        };
        let automatic = self.policy.as_ref().is_some_and(|p| p.mode == "auto");
        let issue = self.error.clone().or_else(|| s.error.clone()).or_else(|| s.limitation.clone());
        div()
            .size_full()
            .flex()
            .font_family("Inter")
            .bg(rgb(BG))
            .text_color(rgb(0xeef3e8))
            .child(
                div()
                    .id("main-content")
                    .flex_1()
                    .min_w_0()
                    .overflow_y_scroll()
                    .p_7()
                    .flex()
                    .flex_col()
                    .gap_5()
                    .child(
                        div()
                            .flex()
                            .justify_between()
                            .items_center()
                            .child(label("Optimus Control"))
                            .child(chip(
                                if self.error.is_some() {
                                    "Unavailable"
                                } else if self.status.is_none() {
                                    "Connecting"
                                } else {
                                    "Connected"
                                },
                                if self.error.is_some() {
                                    0xf6b665
                                } else {
                                    GREEN
                                },
                            )),
                    )
                    .child(
                        div().flex().justify_between().items_center().child(
                            div()
                                .child(
                                    div()
                                        .text_size(px(26.))
                                        .font_weight(FontWeight::SEMIBOLD)
                                        .child(headline),
                                )
                                .child(div().mt_2().text_sm().text_color(rgb(MUTED)).child(
                                    if self.error.is_some() {
                                        "Retrying automatically; controls stay disabled until the backend responds.".into()
                                    } else if health == backend::DisplayHealth::SwitchBlocked {
                                        "Display connected; GPU switching needs recovery.".into()
                                    } else if self.status.is_some() {
                                        s.gpu.clone()
                                    } else {
                                        "Reading display…".into()
                                    },
                                )),
                        ),
                    )
                    .child(self.policy_panel(cx))
                    .child(
                        div()
                            .flex()
                            .gap_3()
                            .child(self.metric(
                                "Refresh rate",
                                if s.refresh.is_empty() {
                                    "—"
                                } else {
                                    &s.refresh
                                },
                                &s.resolution,
                            ))
                            .child(self.metric(
                                "Scale",
                                if s.scale.is_empty() { "—" } else { &s.scale },
                                "Desktop size",
                            ))
                            .child(self.metric(
                                "Display GPU",
                                if self.status.is_none() {
                                    "—"
                                } else if s.native {
                                    "Native"
                                } else {
                                    "Cross-GPU"
                                },
                                if s.native {
                                    "Rendering and display on one GPU"
                                } else {
                                    "Checking…"
                                },
                            )),
                    )
                    .child(
                        div()
                            .flex()
                            .gap_3()
                            .child(self.gpu_card(
                                s.integrated_id.clone(),
                                if s.integrated_name.is_empty() {
                                    "Integrated GPU"
                                } else {
                                    &s.integrated_name
                                },
                                "Integrated graphics",
                                "Integrated",
                                cx,
                            ))
                            .child(self.gpu_card(
                                s.discrete_id.clone(),
                                if s.discrete_name.is_empty() {
                                    "Dedicated GPU"
                                } else {
                                    &s.discrete_name
                                },
                                "Dedicated graphics",
                                "Dedicated",
                                cx,
                            )),
                    )
                    .child(
                        div()
                            .flex()
                            .items_start()
                            .gap_3()
                            .p_4()
                            .rounded_lg()
                            .bg(rgb(0x1e2419))
                            .text_size(px(12.))
                            .text_color(rgb(if issue.is_some() { 0xf6b665 } else { 0xb8c6ac }))
                            .child(if let Some(issue) = issue {
                                issue
                            } else {
                                if automatic && self.message == "Select a display GPU." {
                                "Auto mode controls the display GPU.".into()
                            } else { self.message.clone() }
                            }),
                    )
                    .child(
                        div()
                            .flex()
                            .justify_between()
                            .items_center()
                            .child(label(format!(
                                "{}  •  {}",
                                if s.output.is_empty() {
                                    "Panel unavailable"
                                } else {
                                    &s.output
                                },
                                if self.busy {
                                    "Switching"
                                } else if s.phase == "idle" || s.phase == "unbound" {
                                    "Ready"
                                } else {
                                    &s.phase
                                }
                            )))
                            .child(
                                div()
                                    .id("details")
                                    .cursor_pointer()
                                    .text_size(px(11.))
                                    .text_color(rgb(GREEN))
                                    .child(if self.details {
                                        "Hide activity ↑"
                                    } else {
                                        "View activity ↓"
                                    })
                                    .on_click(cx.listener(|this, _, _, cx| {
                                        this.details = !this.details;
                                        cx.notify();
                                    })),
                            ),
                    )
                    .when(self.details, |el| {
                        el.child(
                            div()
                                .id("activity")
                                .max_h(px(110.))
                                .overflow_y_scroll()
                                .p_3()
                                .rounded_lg()
                                .bg(rgb(0x090b08))
                                .text_size(px(10.))
                                .text_color(rgb(MUTED))
                                .children(if self.logs.is_empty() {
                                    vec![div().child("No switches yet.")]
                                } else {
                                    self.logs.iter().map(|s| div().child(s.clone())).collect()
                                }),
                        )
                    }),
            )
    }
}
fn main() {
    if std::env::args().any(|a| a == "--status") {
        match backend::read_status() {
            Ok(s) => println!("{}", serde_json::to_string_pretty(&s).unwrap()),
            Err(e) => {
                eprintln!("{e}");
                std::process::exit(1);
            }
        }
        return;
    }
    let runtime = std::env::var_os("XDG_RUNTIME_DIR")
        .expect("Launch Optimus Control in your desktop session");
    let _instance = std::fs::OpenOptions::new()
        .create(true)
        .truncate(false)
        .write(true)
        .open(std::path::Path::new(&runtime).join("optimus-control.lock"))
        .expect("Could not open app instance lock");
    if _instance.try_lock().is_err() {
        eprintln!("Optimus Control is already open");
        return;
    }
    Application::new().run(|cx: &mut App| {
        let bounds = Bounds::centered(None, gpui::size(px(1000.), px(760.)), cx);
        cx.open_window(
            WindowOptions {
                window_bounds: Some(WindowBounds::Windowed(bounds)),
                window_min_size: Some(gpui::size(px(860.), px(680.))),
                app_id: Some("dev.optimus.Control".into()),
                titlebar: Some(TitlebarOptions {
                    title: Some("Optimus Control".into()),
                    ..Default::default()
                }),
                ..Default::default()
            },
            |window, cx| {
                window.set_window_title("Optimus Control");
                cx.new(|cx| Control::new(window, cx))
            },
        )
        .expect("Could not open the GPU control window");
        cx.on_window_closed(|cx| {
            if cx.windows().is_empty() {
                cx.quit();
            }
        })
        .detach();
        cx.activate(true);
    });
}
