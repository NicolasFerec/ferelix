use crate::mpv::{Player, Status};
use anyhow::{Context, Result, bail, ensure};
use serde::Deserialize;
use serde_json::{Value, json};
use std::{
    sync::mpsc::{self, RecvTimeoutError, Sender},
    time::{Duration, Instant},
};
use tauri::WebviewWindow;

#[derive(Deserialize)]
pub struct Source {
    pub id: String,
    pub url: String,
    position: f64,
    volume: f64,
    muted: bool,
    passthrough: bool,
    audio: Option<i64>,
    subtitle: Option<i64>,
    video: Option<i64>,
    gamma: Option<f64>,
}

pub enum Action {
    Start(Source, Option<u64>),
    Control(String, String, Value),
    Stop,
}

fn gamma(value: f64) -> String {
    let exponent = if (0.7..=1.3).contains(&value) {
        value
    } else {
        1.
    };
    ((-100. * exponent.ln() / 8f64.ln()).round() as i32).to_string()
}

fn track(p: &Player, kind: &str, index: i64) -> Result<()> {
    let key = match kind {
        "audio" => "aid",
        "sub" => "sid",
        "video" => "vid",
        _ => bail!("track"),
    };
    if index == -1 {
        return p.send(&["set", key, "no"]);
    }
    for i in 0..p.get("track-list/count").parse::<usize>()? {
        let prefix = format!("track-list/{i}/");
        if p.get(&(prefix.clone() + "type")) == kind
            && p.get(&(prefix.clone() + "ff-index")) == index.to_string()
        {
            return p.send(&["set", key, &p.get(&(prefix + "id"))]);
        }
    }
    bail!("missing track")
}
struct Session {
    p: Player,
    source: Source,
    loaded: bool,
    ended: bool,
    closed: bool,
    missing: u8,
    start: Instant,
    last: Instant,
}
impl Session {
    fn new(source: Source, wid: Option<u64>) -> Result<Self> {
        let p = Player::create(false, false, source.passthrough, wid)?;
        p.send(&["set", "pause", "yes"])?;
        p.send(&["set", "keep-open", "yes"])?;
        p.send(&["set", "start", &source.position.max(0.).to_string()])?;
        p.send(&[
            "set",
            "volume",
            &(source.volume.clamp(0., 1.) * 100.).to_string(),
        ])?;
        p.send(&["set", "mute", if source.muted { "yes" } else { "no" }])?;
        p.send(&["set", "gamma", &gamma(source.gamma.unwrap_or(1.))])?;
        p.send(&["loadfile", &source.url])?;
        Ok(Self {
            p,
            source,
            loaded: false,
            ended: false,
            closed: false,
            missing: 0,
            start: Instant::now(),
            last: Instant::now(),
        })
    }
    fn control(&mut self, key: &str, v: Value) -> Result<()> {
        let number = || v.as_f64().context("value");
        match key {
            "seek" => self
                .p
                .send(&["seek", &number()?.max(0.).to_string(), "absolute+exact"]),
            "volume" => self.p.send(&[
                "set",
                "volume",
                &(number()?.clamp(0., 1.) * 100.).to_string(),
            ]),
            "gamma" => self.p.send(&["set", "gamma", &gamma(number()?)]),
            "mute" | "pause" => self.p.send(&[
                "set",
                key,
                if v.as_bool().context("bool")? {
                    "yes"
                } else {
                    "no"
                },
            ]),
            "audio" | "sub" => track(&self.p, key, v.as_i64().context("index")?),
            _ => bail!("command"),
        }
    }
    fn tick(&mut self) -> Result<Option<Value>> {
        let p = &self.p;
        let mut events = vec![];
        // Drain queued messages without blocking the command channel.
        for _ in 0..64 {
            match p.poll(0.) {
                Status::Loaded => {
                    self.loaded = true;
                    for (kind, index) in [
                        ("audio", self.source.audio),
                        ("sub", self.source.subtitle),
                        ("video", self.source.video),
                    ] {
                        if let Some(i) = index {
                            track(p, kind, i)?;
                        }
                    }
                    events.push("loaded");
                }
                Status::Network => {
                    return Ok(Some(json!({"id":self.source.id,"events":["network"]})));
                }
                Status::Failed => bail!("decode"),
                Status::Done => {
                    // Closing mpv's Wayland window must preserve the resume position.
                    self.closed = true;
                    return Ok(Some(json!({"id":self.source.id,"events":["close"]})));
                }
                Status::Eof => events.push("ended"),
                Status::Restart => continue,
                Status::Waiting => break,
            }
        }
        if !self.loaded && events.is_empty() {
            ensure!(self.start.elapsed() < Duration::from_secs(30), "timeout");
            return Ok(None);
        }
        let number = |name| p.get(name).parse::<f64>().unwrap_or_default();
        let width = if p.get("current-vo").is_empty() {
            0.
        } else {
            number("video-out-params/w")
        };
        let paused = p.get("pause") == "yes";
        let time = number("time-pos");
        if self.loaded && !paused && width == 0. && time > 0. {
            self.missing += 1;
            ensure!(self.missing < 10, "video");
        } else {
            self.missing = 0;
        }
        let eof = p.get("eof-reached") == "yes";
        if eof && !self.ended && !events.contains(&"ended") {
            events.push("ended");
        }
        self.ended = eof;
        Ok(Some(
            json!({"id":self.source.id,"videoWidth":width,"time":time,"duration":number("duration"),"cacheSeconds":number("demuxer-cache-duration"),"paused":paused,"events":events}),
        ))
    }
}
pub fn worker(win: WebviewWindow) -> Sender<Action> {
    let (tx, rx) = mpsc::channel();
    std::thread::spawn(move || {
        let mut current: Option<Session> = None;
        let emit = |v: Value| {
            let _ = win.eval(format!("window.__ferelixState?.({v})"));
        };
        let fail = |id: String| emit(json!({"id":id,"events":["error"]}));
        loop {
            let result = if current.is_some() {
                rx.recv_timeout(Duration::from_millis(100))
            } else {
                rx.recv().map_err(|_| RecvTimeoutError::Disconnected)
            };
            match result {
                Err(RecvTimeoutError::Disconnected) => break,
                Ok(Action::Stop) => current = None,
                Ok(Action::Start(source, wid)) => {
                    drop(current.take());
                    let id = source.id.clone();
                    match Session::new(source, wid) {
                        Ok(s) => current = Some(s),
                        Err(_) => fail(id),
                    }
                }
                Ok(Action::Control(id, key, value)) => {
                    if let Some(s) = current.as_mut().filter(|s| s.source.id == id)
                        && s.control(&key, value).is_err()
                    {
                        current = None;
                        fail(id);
                    }
                }
                Err(RecvTimeoutError::Timeout) => {}
            }
            if let Some(s) = current.as_mut()
                && s.last.elapsed() >= Duration::from_millis(95)
            {
                s.last = Instant::now();
                match s.tick() {
                    Ok(Some(v)) => {
                        if s.closed {
                            current = None;
                        }
                        emit(v);
                    }
                    Ok(None) => {}
                    Err(_) => {
                        let id = s.source.id.clone();
                        current = None;
                        fail(id);
                    }
                }
            }
        }
    });
    tx
}
#[test]
fn gamma_limits() {
    assert_eq!(gamma(1.), "0");
    assert_eq!(gamma(0.), "0");
    assert_eq!(gamma(1.3), "-13");
}
