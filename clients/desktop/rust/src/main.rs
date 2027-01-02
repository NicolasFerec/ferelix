#![cfg_attr(target_os = "windows", windows_subsystem = "windows")]
mod api;
mod mpv;

use api::{Card, Client};
use eframe::egui::{self, Color32 as Color, RichText, ViewportCommand, vec2};
use std::sync::{
    Arc,
    atomic::{AtomicBool, Ordering},
    mpsc,
};
use std::time::{Duration, Instant};

const BLUE: Color = Color::from_rgb(26, 116, 255);
const BG: Color = Color::from_rgb(11, 14, 19);
const PANEL: Color = Color::from_rgb(19, 24, 33);
const MUTED: Color = Color::from_rgb(163, 177, 197);

enum Action {
    Login(String, String, String),
    Load(usize, String),
    Play(u64, f64, bool),
    Logout,
}
enum Update {
    Connected,
    Cards(Vec<Card>),
    Ended,
    Error,
}

fn worker(
    ctx: egui::Context,
    rx: mpsc::Receiver<Action>,
    tx: mpsc::Sender<Update>,
    stop: Arc<AtomicBool>,
    probe: bool,
) {
    let mut client = None;
    while let Ok(action) = rx.recv() {
        if stop.load(Ordering::Relaxed) {
            break;
        }
        let result = match action {
            Action::Login(address, user, pass) => Client::login(&address, &user, &pass).map(|c| {
                client = Some(c);
                Update::Connected
            }),
            Action::Logout => {
                client = None;
                continue;
            }
            Action::Load(tab, q) => client
                .as_ref()
                .unwrap()
                .cards(["/items", "/items/resume", "/users/me/watchlist"][tab], &q)
                .map(Update::Cards),
            Action::Play(file, position, pass) => client
                .as_ref()
                .unwrap()
                .play(file, position, probe, pass, &stop)
                .map(|_| Update::Ended),
        };
        let _ = tx.send(result.unwrap_or(Update::Error));
        ctx.request_repaint();
    }
}

struct Reader {
    sender: mpsc::Sender<Action>,
    receiver: mpsc::Receiver<Update>,
    base: String,
    user: String,
    password: String,
    query: String,
    connected: bool,
    busy: bool,
    playing: bool,
    error: bool,
    passthrough: bool,
    tab: usize,
    fr: bool,
    cards: Vec<(Card, Option<egui::TextureHandle>)>,
    probe: bool,
    ready: Option<Instant>,
}
impl Reader {
    fn new(
        ctx: &egui::Context,
        stop: Arc<AtomicBool>,
        port: Option<u16>,
    ) -> (Self, std::thread::JoinHandle<()>) {
        let probe = port.is_some();
        let (sender, rx) = mpsc::channel();
        let (tx, receiver) = mpsc::channel();
        let ui = ctx.clone();
        let thread = std::thread::spawn(move || worker(ui, rx, tx, stop, probe));
        let mut visuals = egui::Visuals::dark();
        visuals.panel_fill = BG;
        visuals.override_text_color = Some(Color::from_rgb(238, 243, 250));
        visuals.selection.bg_fill = BLUE;
        visuals.widgets.hovered.bg_fill = Color::from_rgb(36, 58, 86);
        visuals.extreme_bg_color = Color::from_rgb(26, 33, 45);
        ctx.set_visuals(visuals);
        ctx.style_mut(|s| {
            s.spacing.item_spacing = vec2(12., 12.);
            s.spacing.button_padding = vec2(12., 9.);
            s.animation_time = 0.1;
        });
        let mut app = Self {
            sender,
            receiver,
            base: String::new(),
            user: String::new(),
            password: String::new(),
            query: String::new(),
            connected: false,
            busy: false,
            playing: false,
            error: false,
            passthrough: false,
            tab: 0,
            fr: !std::env::var("LANG").unwrap_or_default().starts_with("en"),
            cards: vec![],
            probe,
            ready: None,
        };
        if let Some(port) = port {
            app.user = "Alex".into();
            app.submit(Action::Login(
                format!("http://127.0.0.1:{port}"),
                "Alex".into(),
                "offline".into(),
            ));
        }
        (app, thread)
    }
    fn t(&self, fr: &'static str, en: &'static str) -> &'static str {
        if self.fr { fr } else { en }
    }
    fn submit(&mut self, action: Action) {
        self.busy = true;
        self.error = false;
        self.playing = matches!(action, Action::Play(..));
        self.sender.send(action).expect("reader worker");
    }
    fn load(&mut self) {
        self.submit(Action::Load(self.tab, self.query.clone()));
    }
    fn nav(&mut self, ctx: &egui::Context) {
        egui::SidePanel::left("nav")
            .exact_width(186.)
            .resizable(false)
            .frame(egui::Frame::new().fill(PANEL).inner_margin(18))
            .show(ctx, |ui| {
                ui.add_space(8.);
                ui.horizontal(|ui| {
                    let (r, _) = ui.allocate_exact_size(vec2(31., 34.), egui::Sense::hover());
                    let point = |x, y| r.min + vec2(x, y);
                    ui.painter().rect_filled(
                        egui::Rect::from_min_size(r.min, vec2(9., 34.)),
                        0,
                        BLUE,
                    );
                    for (y, width) in [(0., 32.), (14., 26.)] {
                        ui.painter().add(egui::Shape::convex_polygon(
                            vec![
                                point(0., y),
                                point(width, y),
                                point(width - 6., y + 8.),
                                point(0., y + 8.),
                            ],
                            BLUE,
                            egui::Stroke::NONE,
                        ));
                    }
                    ui.label(RichText::new("Ferelix").strong().size(24.));
                });
                ui.add_space(26.);
                if self.connected {
                    for (i, text) in self.tabs().into_iter().enumerate() {
                        let fill = if i == self.tab {
                            Color::from_rgb(26, 48, 82)
                        } else {
                            Color::TRANSPARENT
                        };
                        if ui
                            .add_enabled(
                                !self.busy,
                                egui::Button::new(RichText::new(text).size(15.))
                                    .fill(fill)
                                    .min_size(vec2(148., 40.)),
                            )
                            .clicked()
                        {
                            self.tab = i;
                            self.query.clear();
                            self.load();
                        }
                    }
                }
                ui.with_layout(egui::Layout::bottom_up(egui::Align::Min), |ui| {
                    if ui
                        .button(if self.fr { "English" } else { "Français" })
                        .clicked()
                    {
                        self.fr = !self.fr;
                    }
                    if self.connected {
                        if ui
                            .add_enabled(
                                !self.busy,
                                egui::Button::new(self.t("Déconnexion", "Sign out")),
                            )
                            .clicked()
                        {
                            let _ = self.sender.send(Action::Logout);
                            self.connected = false;
                            self.cards.clear();
                            self.query.clear();
                            self.error = false;
                            self.tab = 0;
                        }
                        ui.label(RichText::new(&self.user).strong());
                        let label = self.t("Audio direct (HDMI)", "Audio passthrough");
                        ui.checkbox(&mut self.passthrough, label);
                    }
                });
            });
    }
    fn tabs(&self) -> [&'static str; 3] {
        [
            self.t("Bibliothèque", "Library"),
            self.t("Reprendre", "Continue watching"),
            self.t("Ma liste", "Watchlist"),
        ]
    }
    fn login(&mut self, ui: &mut egui::Ui) {
        ui.add_space(72.);
        ui.vertical_centered(|ui| {
            ui.set_max_width(360.);
            ui.heading(self.t("Connexion à Ferelix", "Sign in to Ferelix"));
            ui.add_space(12.);
            let name = self.t("Identifiant", "Username");
            let password = self.t("Mot de passe", "Password");
            ui.add(
                egui::TextEdit::singleline(&mut self.base)
                    .hint_text("https://…")
                    .desired_width(340.)
                    .margin(10),
            );
            ui.add(
                egui::TextEdit::singleline(&mut self.user)
                    .hint_text(name)
                    .desired_width(340.)
                    .margin(10),
            );
            let enter = ui
                .add(
                    egui::TextEdit::singleline(&mut self.password)
                        .password(true)
                        .hint_text(password)
                        .desired_width(340.)
                        .margin(10),
                )
                .lost_focus()
                && ui.input(|i| i.key_pressed(egui::Key::Enter));
            if (ui
                .add_enabled(
                    !self.busy,
                    egui::Button::new(self.t("Se connecter", "Sign in"))
                        .fill(BLUE)
                        .min_size(vec2(360., 40.)),
                )
                .clicked()
                || enter)
                && !self.busy
            {
                let pass = std::mem::take(&mut self.password);
                self.submit(Action::Login(self.base.clone(), self.user.clone(), pass));
            }
        });
    }
    fn library(&mut self, ui: &mut egui::Ui) {
        ui.horizontal(|ui| {
            ui.label(RichText::new(self.tabs()[self.tab]).size(25.).strong());
            if self.tab == 0 {
                ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                    let go = ui
                        .add_enabled(
                            !self.busy,
                            egui::Button::new(self.t("Rechercher", "Search")).fill(BLUE),
                        )
                        .clicked();
                    let hint = self.t("Titre…", "Title…");
                    let enter = ui
                        .add(
                            egui::TextEdit::singleline(&mut self.query)
                                .desired_width(210.)
                                .hint_text(hint)
                                .margin(8),
                        )
                        .lost_focus()
                        && ui.input(|i| i.key_pressed(egui::Key::Enter));
                    if (go || enter) && !self.busy {
                        self.load();
                    }
                });
            }
        });
        ui.add_space(12.);
        if self.cards.is_empty() && !self.busy && !self.error {
            ui.label(self.t("Aucun titre disponible.", "No titles available."));
        }
        let mut play = None;
        egui::ScrollArea::vertical().show(ui, |ui| {
            let cols = (ui.available_width() / 173.).floor().max(1.) as usize;
            let w = ((ui.available_width() - 16.) / cols as f32 - 16.).min(215.);
            egui::Grid::new("covers")
                .spacing(vec2(16., 22.))
                .show(ui, |ui| {
                    for (i, (card, image)) in self.cards.iter().enumerate() {
                        let enabled = card.file.is_some() && !self.busy;
                        let (r, response) = ui.allocate_exact_size(
                            vec2(w, w * 1.5 + 48.),
                            if enabled {
                                egui::Sense::click()
                            } else {
                                egui::Sense::hover()
                            },
                        );
                        let poster = egui::Rect::from_min_size(r.min, vec2(w, w * 1.5));
                        let p = ui.painter();
                        p.rect_filled(poster, 8, PANEL);
                        if let Some(texture) = image {
                            egui::Image::new(texture)
                                .corner_radius(8)
                                .paint_at(ui, poster);
                        }
                        if card.progress > 0. {
                            p.rect_filled(
                                egui::Rect::from_min_size(
                                    poster.left_bottom() - vec2(0., 4.),
                                    vec2(w * card.progress / 100., 4.),
                                ),
                                1,
                                BLUE,
                            );
                        }
                        if enabled && (response.hovered() || response.has_focus()) {
                            p.rect_stroke(
                                poster,
                                8,
                                egui::Stroke::new(2., BLUE),
                                egui::StrokeKind::Inside,
                            );
                            let c = poster.center();
                            p.circle_filled(c, 21., BLUE);
                            p.add(egui::Shape::convex_polygon(
                                vec![c + vec2(-5., -9.), c + vec2(10., 0.), c + vec2(-5., 9.)],
                                Color::WHITE,
                                egui::Stroke::NONE,
                            ));
                        }
                        let label = if card.file.is_none() {
                            self.t("Série ou indisponible", "Series or unavailable")
                        } else {
                            &card.year
                        };
                        for (dy, text, size, color) in [
                            (9., card.title.as_str(), 15., Color::WHITE),
                            (30., label, 13., MUTED),
                        ] {
                            let galley =
                                p.layout(text.into(), egui::FontId::proportional(size), color, w);
                            p.with_clip_rect(p.clip_rect().intersect(egui::Rect::from_min_size(
                                poster.left_bottom() + vec2(0., dy),
                                vec2(w, 20.),
                            )))
                            .galley(
                                poster.left_bottom() + vec2(0., dy),
                                galley,
                                color,
                            );
                        }
                        if response.clicked() {
                            play = Some(i);
                        }
                        response.on_hover_text(&card.title);
                        if (i + 1) % cols == 0 {
                            ui.end_row();
                        }
                    }
                });
        });
        if let Some(i) = play {
            let card = &self.cards[i].0;
            if let Some(file) = card.file {
                self.submit(Action::Play(file, card.position, self.passthrough));
            }
        }
    }
    fn automate(&mut self, ctx: &egui::Context) {
        if let Some(start) = self.ready {
            if let Some(image) = ctx.input(|i| {
                i.events.iter().find_map(|e| {
                    if let egui::Event::Screenshot { image, .. } = e {
                        Some(image.clone())
                    } else {
                        None
                    }
                })
            }) {
                let bytes: Vec<_> = image.pixels.iter().flat_map(|p| p.to_array()).collect();
                image::save_buffer(
                    "catalogue.png",
                    &bytes,
                    image.width() as u32,
                    image.height() as u32,
                    image::ColorType::Rgba8,
                )
                .unwrap();
                println!("IDLE");
            }
            if start.elapsed() >= Duration::from_secs(5) {
                self.ready = None;
                self.submit(Action::Play(9, 0., false));
            } else {
                ctx.request_repaint_after(
                    Duration::from_secs(5) - start.elapsed().min(Duration::from_secs(5)),
                );
            }
        }
    }
}
impl eframe::App for Reader {
    fn update(&mut self, ctx: &egui::Context, _: &mut eframe::Frame) {
        while let Ok(event) = self.receiver.try_recv() {
            self.busy = false;
            self.playing = false;
            match event {
                Update::Connected => {
                    self.connected = true;
                    self.load();
                }
                Update::Cards(cards) => {
                    self.cards = cards
                        .into_iter()
                        .map(|mut card| {
                            let tex = card.poster.take().map(|img| {
                                ctx.load_texture("cover", img, egui::TextureOptions::LINEAR)
                            });
                            (card, tex)
                        })
                        .collect();
                    reclaim();
                    if self.probe {
                        self.ready = Some(Instant::now());
                        if std::env::var_os("FERELIX_CAPTURE").is_some() {
                            ctx.send_viewport_cmd(ViewportCommand::Screenshot(Default::default()));
                        } else {
                            println!("IDLE");
                        }
                    }
                }
                Update::Ended | Update::Error => {
                    self.error = matches!(event, Update::Error);
                    if self.probe {
                        println!("{}", if self.error { "FAILED" } else { "END" });
                        ctx.send_viewport_cmd(ViewportCommand::Close);
                    }
                }
            }
        }
        self.nav(ctx);
        egui::CentralPanel::default()
            .frame(egui::Frame::new().fill(BG).inner_margin(32))
            .show(ctx, |ui| {
                if self.error {
                    ui.colored_label(
                        Color::LIGHT_RED,
                        self.t(
                            "Échec de la requête ou de la lecture.",
                            "Request or playback failed.",
                        ),
                    );
                }
                if self.playing {
                    ui.label(self.t(
                        "Lecture dans la fenêtre vidéo · Q pour fermer",
                        "Playing in video window · Q to close",
                    ));
                } else if self.busy {
                    ui.label(self.t("Chargement…", "Loading…"));
                }
                if self.connected {
                    self.library(ui);
                } else {
                    self.login(ui);
                }
            });
        if self.probe {
            self.automate(ctx);
        }
    }
}
fn main() -> eframe::Result {
    if std::env::args().nth(1).as_deref() == Some("--check-player") {
        let supported = mpv::Player::new(false, false, false)
            .is_ok_and(|p| p.codecs().split(',').any(|c| c == "hevc"));
        std::process::exit(if supported { 0 } else { 1 });
    }
    let port = std::env::args()
        .nth(1)
        .filter(|s| s == "--probe")
        .map(|_| std::env::args().nth(2).unwrap().parse::<u16>().unwrap());
    let options = eframe::NativeOptions {
        renderer: eframe::Renderer::Glow,
        viewport: egui::ViewportBuilder::default()
            .with_inner_size([1216., 800.])
            .with_min_inner_size([760., 520.]),
        ..Default::default()
    };
    let stop = Arc::new(AtomicBool::new(false));
    let mut worker = None;
    let result = eframe::run_native(
        "Ferelix",
        options,
        Box::new(|cc| {
            let (app, handle) = Reader::new(&cc.egui_ctx, stop.clone(), port);
            worker = Some(handle);
            Ok(Box::new(app))
        }),
    );
    stop.store(true, Ordering::Relaxed);
    if let Some(worker) = worker {
        let _ = worker.join();
    }
    result
}

// glibc can retain the temporary image and graphics initialization allocations.
// Ask for unused pages back once after startup, never in the per-frame path.
fn reclaim() {
    #[cfg(all(target_os = "linux", target_env = "gnu"))]
    {
        unsafe extern "C" {
            fn malloc_trim(pad: usize) -> i32;
        }
        // SAFETY: glibc's thread-safe allocator entry point takes no pointers.
        unsafe {
            malloc_trim(0);
        }
    }
}
