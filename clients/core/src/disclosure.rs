//! Which hosted services the brain sends the screen, text or audio to, read
//! from its `session.created` (provider, decider, stt), so the client says it
//! at the start of every run, as the Mac app's disclosure does. A brain can
//! use a company because its key is in the shell it was started from; this
//! line is where the user sees that.
//!
//! A loopback hop is not evidence that OpenCode inference stays local.
//! V1 cannot pin hosted profiles, so their acceptance lasts one run only.
//! The caller uses one Routes value for its disclosure and consent decision.

use std::net::IpAddr;

use crate::protocol::SessionCreated;

/// Specs that send nothing anywhere, including the speech models the brain
/// runs itself (audio/local_speech.py).
const OFFLINE: &[&str] = &[
    "local",
    "heuristic",
    "none",
    "fake",
    "off",
    "whisper-local",
    "parakeet",
    "canary",
    "whisper",
];

fn company(vendor: &str) -> Option<&'static str> {
    Some(match vendor {
        "openrouter" => "OpenRouter",
        "openai" | "openai-responses" | "openai-realtime" | "realtime" | "openai-decisions" | "decisions"
        | "chatgpt" | "codex" => "OpenAI",
        "anthropic" | "claude" => "Anthropic",
        "gemini" | "google" | "gemini-live" | "gemini-computer-use" => "Google",
        "deepseek" => "DeepSeek",
        "dashscope" | "qwen" | "qwen-omni" => "Alibaba Cloud",
        "vercel" => "Vercel",
        "groq" => "Groq",
        "jev" | "typesafe" => "TypeSafe",
        _ => return None,
    })
}

/// The company behind a routed model id (`google/gemini-3.1-flash-lite`).
fn model_company(model: &str) -> Option<&'static str> {
    let (prefix, _) = model.split_once('/')?;
    Some(match prefix.to_ascii_lowercase().as_str() {
        "google" => "Google",
        "openai" => "OpenAI",
        "anthropic" => "Anthropic",
        "meta-llama" | "meta" => "Meta",
        "mistralai" | "mistral" => "Mistral",
        "qwen" => "Alibaba Cloud",
        "x-ai" | "xai" => "xAI",
        "deepseek" => "DeepSeek",
        "moonshotai" => "Moonshot AI",
        "z-ai" => "Zhipu AI",
        "amazon" => "Amazon",
        "microsoft" => "Microsoft",
        "cohere" => "Cohere",
        _ => return None,
    })
}

fn self_hosted(vendor: &str) -> Option<&'static str> {
    Some(match vendor {
        "ollama" => "Ollama",
        "lmstudio" => "LM Studio",
        "vllm" => "vLLM",
        "nemotron" => "Nemotron",
        "openai-compatible" => "OpenAI-compatible",
        _ => return None,
    })
}

/// The host of `url`, without scheme, credentials, port or IPv6 brackets.
fn host(url: &str) -> &str {
    let rest = url.split_once("://").map_or(url, |(_, r)| r);
    let authority = rest.split(['/', '?', '#']).next().unwrap_or("");
    let authority = authority.rsplit_once('@').map_or(authority, |(_, a)| a);
    if let Some(v6) = authority.strip_prefix('[') {
        return v6.split(']').next().unwrap_or("");
    }
    authority.split(':').next().unwrap_or("")
}

fn is_loopback(host: &str) -> bool {
    host.eq_ignore_ascii_case("localhost") || host.parse::<IpAddr>().is_ok_and(|ip| ip.is_loopback())
}

/// An Ollama cloud model (`gemma4:cloud`, `qwen3-vl:235b-cloud`): the server
/// on this computer passes its requests on to Ollama's servers, whatever its
/// address. Ollama also answers as `openai-compatible`, so the tag counts for
/// every vendor (the brain's rule, safety/egress.py `_ollama_cloud`).
fn ollama_cloud(spec: &str) -> bool {
    let spec = spec.trim().to_ascii_lowercase();
    spec.ends_with(":cloud") || spec.ends_with("-cloud")
}

/// Who `spec` sends data to; None when it stays on this computer.
/// `base_url`: a self-hosted vendor's address as the brain reads it (None:
/// not known here).
pub fn recipient(spec: &str, base_url: &dyn Fn(&str) -> Option<String>) -> Option<String> {
    if !public_id(spec.trim()) {
        return Some(UNKNOWN.into());
    }
    screen_recipient(spec, base_url, Some(true))
}

/// [`recipient`] for a job that gets the screen (the planner, the safety
/// check). `screen_local`: what the brain reported in `session.created`. A
/// self-hosted server counts as this computer only when the brain says the
/// screen stays on it and the address known here, if any, is loopback: the
/// brain may read another address than this shell (its own environment or
/// config file). Anything else, unknown or garbled, is named.
fn screen_recipient(
    spec: &str,
    base_url: &dyn Fn(&str) -> Option<String>,
    screen_local: Option<bool>,
) -> Option<String> {
    let spec = spec.trim();
    if spec.is_empty() {
        return None;
    }
    let (vendor, rest) = spec.split_once(':').unwrap_or((spec, ""));
    let vendor = vendor.trim().to_ascii_lowercase();
    let rest = rest.trim();
    if OFFLINE.contains(&vendor.as_str()) {
        return None;
    }
    if vendor == "structured" {
        return screen_recipient(rest, base_url, screen_local); // structured:<provider spec>
    }
    if (vendor == "jev" || vendor == "typesafe") && rest.to_ascii_lowercase().starts_with("openrouter:") {
        return Some("OpenRouter".into());
    }
    if vendor == "opencode" {
        return Some(opencode_name(rest));
    }
    if let Some(label) = self_hosted(&vendor) {
        if ollama_cloud(rest) {
            return Some(format!("Ollama's cloud ({rest})"));
        }
        let set_in_brain = || Some(format!("the {label} server set in the brain's config"));
        return match base_url(&vendor).filter(|u| !u.trim().is_empty()) {
            Some(url) if is_loopback(host(url.trim())) && screen_local == Some(true) => None,
            Some(url) if is_loopback(host(url.trim())) => set_in_brain(),
            Some(url) if host(url.trim()).is_empty() => set_in_brain(),
            Some(url) => Some(format!("the {label} server at {}", host(url.trim()))),
            // Ollama, LM Studio, vLLM and Nemotron default to this computer.
            None if vendor != "openai-compatible" && screen_local == Some(true) => None,
            None => set_in_brain(),
        };
    }
    let Some(company) = company(&vendor) else {
        return Some(vendor); // unknown here: say what the brain said
    };
    match model_company(rest) {
        Some(routed) if routed != company => Some(format!("{company} ({routed} model)")),
        _ => Some(company.into()),
    }
}

/// The brain itself, when `brain_url` is not on this computer: the screen
/// goes to that machine before any model sees it.
pub fn brain_recipient(brain_url: &str) -> Option<String> {
    let host = host(brain_url.trim());
    (!host.is_empty() && !is_loopback(host)).then(|| format!("the brain at {host}"))
}

/// A single potential destination of a role, not an assertion that the role ran.
struct Route {
    role: &'static str,
    name: Option<String>,
    /// Non-secret canonical identity, independent of the display label. V1
    /// proves no downstream hosted profile: only positively local routes can
    /// have a durable receipt. Unpinned routes require consent on every run.
    local_id: Option<String>,
}

const UNKNOWN: &str = "an unknown service";
const UNCERTAIN_SCREEN: &str = "an unconfirmed screen or app-text destination";
pub const OPENCODE_BLOCK: &str = "OpenCode is fixture-only: no desktop capture or task was started. Select a supported planner and safety check in the Freefall brain; a local OpenCode bridge does not verify its model service or isolation.";

/// Allow safe public catalog IDs for display and receipts only; never echo an
/// endpoint, credentials, control characters, query string or arbitrary spec.
fn public_id(s: &str) -> bool {
    !s.is_empty()
        && s.len() <= 256
        && s.bytes().all(|b| b.is_ascii_alphanumeric() || b"._-/:".contains(&b))
        && s.split('/')
            .all(|segment| !segment.is_empty() && segment != "." && segment != "..")
}

fn opencode_name(rest: &str) -> String {
    match rest.split_once('/') {
        Some((p, m)) if rest.len() + "opencode:".len() <= 256 && public_id(rest) && !p.contains(':') => {
            format!("OpenCode via {p}/{m} (configured model service; destination unverified)")
        }
        _ => "OpenCode (unverified model route)".into(),
    }
}

/// One immutable description is used to print the disclosure, decide whether
/// capture is permitted, ask consent and derive its receipt.
pub struct Routes {
    routes: Vec<Route>,
    brain: Option<String>,
    uncertainty: bool,
    block: Option<&'static str>,
}
impl Routes {
    pub fn task_allowed(&self) -> Result<(), &'static str> {
        self.block.map_or(Ok(()), Err)
    }

    pub fn receipt(&self, session_only: bool) -> Option<Vec<String>> {
        if session_only || self.uncertainty || self.brain.is_some() || self.block.is_some() {
            return None;
        }
        self.routes
            .iter()
            .map(|r| Some(format!("full/{}/{}", r.role, r.local_id.as_ref()?)))
            .collect()
    }

    // Do not coalesce branches/roles just because the vendor displays as
    // the same company. "Done" and "other" are possible, not simultaneous.
    fn named(&self) -> Vec<String> {
        self.routes
            .iter()
            .filter_map(|r| Some(format!("{} ({})", r.name.as_ref()?, r.role)))
            .collect()
    }

    pub fn recipients(&self) -> Vec<String> {
        let mut names = self.named();
        if self.uncertainty {
            names.push(UNCERTAIN_SCREEN.into());
        }
        names.extend(self.brain.clone());
        names
    }

    pub fn line(&self) -> String {
        let names = self.named().join("; ");
        let mut line = match &self.brain {
            Some(brain) => {
                let hosted = if names.is_empty() {
                    "it names no hosted service".into()
                } else {
                    format!("hosted services it sends them on to: {names}")
                };
                format!("screen, text and audio go to {brain}, not this computer; {hosted}")
            }
            None if !names.is_empty() => format!("hosted services the brain sends screen, text or audio to: {names}"),
            None if self.uncertainty => "screen destination unconfirmed".into(),
            None => "hosted services: none, the brain's planner, safety check and speech-to-text stay on this computer"
                .into(),
        };
        if self.uncertainty {
            line.push_str("; the brain cannot confirm that screen and app text stay on this computer");
        }
        line
    }

    fn leaf(&mut self, role: &'static str, spec: &str, base: &dyn Fn(&str) -> Option<String>, local: Option<bool>) {
        let mut leaf = spec.trim();
        if let Some((vendor, tail)) = leaf.split_once(':')
            && vendor.trim().eq_ignore_ascii_case("structured")
        {
            leaf = tail.trim();
        }
        let (vendor, rest) = leaf.split_once(':').unwrap_or((leaf, ""));
        let vendor = vendor.trim().to_ascii_lowercase();
        let route = if vendor == "opencode" {
            self.block = Some(OPENCODE_BLOCK);
            Route {
                role,
                name: Some(opencode_name(rest)),
                local_id: None,
            }
        } else if matches!(vendor.as_str(), "structured" | "split") || leaf.contains('|') {
            self.invalid(role);
            return;
        } else if leaf.is_empty() || !public_id(leaf) {
            Route {
                role,
                name: Some(UNKNOWN.into()),
                local_id: None,
            }
        } else {
            let name = screen_recipient(leaf, base, local);
            let local_id = name.is_none().then(|| format!("{vendor}:{rest}"));
            Route { role, name, local_id }
        };
        self.routes.push(route);
    }

    fn invalid(&mut self, role: &'static str) {
        self.block = Some(
            "No desktop capture or task was started: invalid or unsupported compound model route. Check the planner and safety check in the Freefall brain.",
        );
        self.routes.push(Route {
            role,
            name: Some(UNKNOWN.into()),
            local_id: None,
        });
    }
}

pub fn resolve(created: &SessionCreated, base: &dyn Fn(&str) -> Option<String>, brain_url: &str) -> Routes {
    let brain = brain_recipient(brain_url);
    let local = if brain.is_some() {
        Some(false)
    } else {
        created.screen_local
    };
    let mut result = Routes {
        routes: vec![],
        brain,
        uncertainty: created.screen_local != Some(true),
        block: None,
    };
    result.leaf("planner", created.provider.as_deref().unwrap_or(""), base, local);
    let decider = created.decider.as_deref().unwrap_or("").trim();
    if let Some((_, tail)) = decider
        .split_once(':')
        .filter(|(v, _)| v.trim().eq_ignore_ascii_case("split"))
    {
        if let Some((done, other)) = tail.split_once('|')
            && !done.trim().is_empty()
            && !other.trim().is_empty()
            && !other.contains('|')
        {
            result.leaf("safety check: done", done, base, local);
            result.leaf("safety check: other", other, base, local);
        } else {
            result.invalid("safety check");
        }
    } else {
        result.leaf("safety check", decider, base, local);
    }
    if created.voice_local == Some(true) {
        // A contradictory OpenCode STT spec is not a verified route either.
        let stt = created.stt.as_deref().unwrap_or("").trim();
        if stt.to_ascii_lowercase().contains("opencode:") || stt.eq_ignore_ascii_case("opencode") {
            result.block = Some(OPENCODE_BLOCK);
        }
        result.routes.push(Route {
            role: "speech-to-text",
            name: None,
            local_id: Some("brain-reports-local".into()),
        });
    } else {
        result.leaf(
            "speech-to-text",
            created.stt.as_deref().unwrap_or(""),
            base,
            created.voice_local,
        );
    }
    result
}

pub fn recipients(created: &SessionCreated, base: &dyn Fn(&str) -> Option<String>) -> Vec<String> {
    recipients_for(created, base, crate::protocol::DEFAULT_BRAIN_URL)
}
pub fn recipients_for(created: &SessionCreated, base: &dyn Fn(&str) -> Option<String>, brain_url: &str) -> Vec<String> {
    resolve(created, base, brain_url).recipients()
}
pub fn line(created: &SessionCreated, base: &dyn Fn(&str) -> Option<String>) -> String {
    line_for(created, base, crate::protocol::DEFAULT_BRAIN_URL)
}
pub fn line_for(created: &SessionCreated, base: &dyn Fn(&str) -> Option<String>, brain_url: &str) -> String {
    resolve(created, base, brain_url).line()
}

#[cfg(test)]
mod tests {
    use super::*;

    fn none(_: &str) -> Option<String> {
        None
    }

    fn created(provider: &str, decider: &str, stt: &str, voice_local: bool) -> SessionCreated {
        SessionCreated {
            session: "s".into(),
            brain: "freefall/0.2".into(),
            missing_key_env: None,
            provider: Some(provider.into()),
            decider: Some(decider.into()),
            stt: Some(stt.into()),
            voice_local: Some(voice_local),
            // What a brain with a local planner and safety check reports;
            // hosted companies are named whatever it says.
            screen_local: Some(true),
            owner_proof: None,
        }
    }

    #[test]
    fn a_key_in_the_shell_shows_up_as_a_named_company() {
        let c = created(
            "anthropic:claude-sonnet-5",
            "openai:gpt-6-luna",
            "openai:gpt-4o-mini-transcribe",
            false,
        );
        assert_eq!(
            line(&c, &none),
            "hosted services the brain sends screen, text or audio to: Anthropic (planner); \
             OpenAI (safety check); OpenAI (speech-to-text)"
        );
    }

    #[test]
    fn recipients_are_the_companies_the_line_names() {
        let c = created(
            "anthropic:claude-sonnet-5",
            "openai:gpt-6-luna",
            "openai:gpt-4o-mini-transcribe",
            false,
        );
        assert_eq!(
            recipients(&c, &none),
            [
                "Anthropic (planner)",
                "OpenAI (safety check)",
                "OpenAI (speech-to-text)"
            ]
        );
        let local = created("ollama:qwen2.5vl:7b", "local", "off", false);
        assert!(recipients(&local, &none).is_empty());
    }

    #[test]
    fn an_older_brain_that_does_not_say_is_named_as_unknown() {
        let mut old = created("ollama:qwen2.5vl:7b", "local", "", false);
        old.stt = None;
        old.voice_local = None;
        old.screen_local = None;
        // It does not say where its Ollama server is: named, not "this computer".
        assert_eq!(
            line(&old, &none),
            "hosted services the brain sends screen, text or audio to: \
             the Ollama server set in the brain's config (planner); an unknown service (speech-to-text); the brain cannot confirm that screen and app text stay on this computer"
        );
        old.voice_local = Some(true);
        old.screen_local = Some(true);
        assert!(line(&old, &none).starts_with("hosted services: none"));
    }

    #[test]
    fn offline_jobs_and_local_voice_are_not_named() {
        let c = created("ollama:qwen2.5vl:7b", "local", "openai:gpt-4o-mini-transcribe", true);
        assert_eq!(
            line(&c, &none),
            "hosted services: none, the brain's planner, safety check and speech-to-text stay on this computer"
        );
        let off = created("openrouter:google/gemini-3.1-flash-lite", "local", "off", false);
        assert_eq!(
            line(&off, &none),
            "hosted services the brain sends screen, text or audio to: OpenRouter (Google model) (planner)"
        );
    }

    #[test]
    fn specs_name_their_company_like_the_app() {
        assert_eq!(recipient("openai:gpt-6-luna", &none).as_deref(), Some("OpenAI"));
        assert_eq!(
            recipient("structured:openrouter:google/gemini-2.5-flash", &none).as_deref(),
            Some("OpenRouter (Google model)")
        );
        assert_eq!(
            recipient("jev:openrouter:typesafe/jev-1.14", &none).as_deref(),
            Some("OpenRouter")
        );
        assert_eq!(recipient("jev", &none).as_deref(), Some("TypeSafe"));
        assert_eq!(recipient("groq:whisper-large-v3", &none).as_deref(), Some("Groq"));
        assert_eq!(recipient("whisper-local", &none), None);
        for local in ["parakeet:v3", "canary:180m-flash", "whisper:small", "off"] {
            assert_eq!(recipient(local, &none), None, "{local}");
        }
        assert_eq!(recipient("someco:model", &none).as_deref(), Some("someco"));
    }

    #[test]
    fn self_hosted_servers_are_named_only_off_this_computer() {
        let lan = |_: &str| Some("http://gpu-box.lan:8000/v1".to_string());
        let lo = |_: &str| Some("http://127.0.0.1:11434".to_string());
        let v6 = |_: &str| Some("http://[::1]:8000/v1".to_string());
        assert_eq!(recipient("nemotron", &none), None);
        assert_eq!(recipient("ollama:qwen2.5vl:7b", &lo), None);
        assert_eq!(recipient("vllm:x", &v6), None);
        assert_eq!(
            recipient("nemotron", &lan).as_deref(),
            Some("the Nemotron server at gpu-box.lan")
        );
        assert_eq!(
            recipient("openai-compatible:x", &none).as_deref(),
            Some("the OpenAI-compatible server set in the brain's config")
        );
    }

    #[test]
    fn a_brain_on_another_machine_is_a_recipient() {
        assert_eq!(
            brain_recipient("ws://gpu-box.lan:8765/v1/session").as_deref(),
            Some("the brain at gpu-box.lan")
        );
        assert_eq!(brain_recipient("ws://127.0.0.1:8765/v1/session"), None);
        assert_eq!(brain_recipient("ws://[::1]:8765/v1/session"), None);
        assert_eq!(brain_recipient("ws://localhost:8765/v1/session"), None);
    }

    const LOCAL_LINE: &str =
        "hosted services: none, the brain's planner, safety check and speech-to-text stay on this computer";

    /// A brain started with `FREEFALL_OLLAMA_BASE_URL=https://ollama.example.com`
    /// in its own shell: this shell does not have it, the brain reports
    /// screen_local false.
    #[test]
    fn a_remote_ollama_only_the_brain_knows_is_not_this_computer() {
        let mut c = created("ollama:qwen2.5vl:7b", "local", "off", false);
        c.screen_local = Some(false);
        assert_eq!(
            line(&c, &none),
            "hosted services the brain sends screen, text or audio to: \
             the Ollama server set in the brain's config (planner); the brain cannot confirm that screen and app text stay on this computer"
        );
        // This shell sets a loopback address, the brain reads another one.
        let lo = |_: &str| Some("http://127.0.0.1:11434".to_string());
        assert_eq!(
            recipients(&c, &lo),
            [
                "the Ollama server set in the brain's config (planner)",
                UNCERTAIN_SCREEN
            ]
        );
        // Known here: named by its host.
        let remote = |_: &str| Some("https://ollama.example.com".to_string());
        assert_eq!(
            recipients(&c, &remote),
            ["the Ollama server at ollama.example.com (planner)", UNCERTAIN_SCREEN]
        );
        // A garbled address names no host, and is still not this computer.
        let garbled = |_: &str| Some("https://".to_string());
        c.screen_local = Some(true);
        assert_eq!(
            recipients(&c, &garbled),
            ["the Ollama server set in the brain's config (planner)"]
        );
    }

    /// `base_urls.vllm = "https://gpu.example.com/v1"` in the brain's config
    /// file, for the safety check.
    #[test]
    fn a_remote_base_urls_entry_for_the_safety_check_is_named() {
        let mut c = created("ollama:qwen2.5vl:7b", "structured:vllm:qwen", "off", false);
        c.screen_local = Some(false);
        assert_eq!(
            line(&c, &none),
            "hosted services the brain sends screen, text or audio to: \
             the Ollama server set in the brain's config (planner); \
             the vLLM server set in the brain's config (safety check); the brain cannot confirm that screen and app text stay on this computer"
        );
    }

    #[test]
    fn an_ollama_cloud_tag_leaves_this_computer_whatever_the_address() {
        let lo = |_: &str| Some("http://127.0.0.1:11434".to_string());
        // Even a brain that says the screen stays (an older or wrong one).
        let c = created("ollama:gemma4:cloud", "local", "off", false);
        assert_eq!(recipients(&c, &lo), ["Ollama's cloud (gemma4:cloud) (planner)"]);
        assert_ne!(line(&c, &lo), LOCAL_LINE);
        for spec in [
            "ollama:qwen3-vl:235b-cloud",
            "ollama:Qwen3-VL:235B-Cloud",
            "openai-compatible:gemma4:cloud",
            "structured:ollama:gemma4:cloud",
        ] {
            let name = screen_recipient(spec, &lo, Some(true)).unwrap_or_default();
            assert!(name.starts_with("Ollama's cloud ("), "{spec}: {name}");
        }
        // Only the tag's end says so.
        assert_eq!(screen_recipient("ollama:cloud-vl:7b", &lo, Some(true)), None);
    }

    #[test]
    fn a_missing_or_garbled_screen_local_is_not_this_computer() {
        for extra in [
            "",
            r#","screen_local":"true""#,
            r#","screen_local":1"#,
            r#","screen_local":null"#,
        ] {
            let text = format!(
                r#"{{"session":"s","brain":"b","provider":"ollama:qwen2.5vl:7b","decider":"local",
                "stt":"off","voice_local":false{extra}}}"#
            );
            let c: SessionCreated = serde_json::from_str(&text).unwrap();
            assert_eq!(c.screen_local, None, "{extra}");
            assert_eq!(
                recipients(&c, &none),
                [
                    "the Ollama server set in the brain's config (planner)",
                    UNCERTAIN_SCREEN
                ],
                "{extra}"
            );
        }
    }

    #[test]
    fn a_real_local_ollama_still_stays_on_this_computer() {
        let lo = |_: &str| Some("http://127.0.0.1:11434".to_string());
        let v6 = |_: &str| Some("http://[::1]:11434".to_string());
        let named = |_: &str| Some("http://localhost:11434/v1".to_string());
        let c = created(
            "ollama:qwen2.5vl:7b",
            "structured:ollama:qwen2.5vl:7b",
            "parakeet:v3",
            false,
        );
        for base in [&none as &dyn Fn(&str) -> Option<String>, &lo, &v6, &named] {
            assert_eq!(line(&c, base), LOCAL_LINE);
            assert!(recipients(&c, base).is_empty());
        }
    }

    /// `--brain ws://gpu-box.lan:8765/...`: that brain's Ollama is on its own
    /// loopback, so it reports screen_local true. That speaks of gpu-box.lan,
    /// not of this computer.
    #[test]
    fn a_brain_on_another_machine_is_never_this_computer() {
        let remote = "ws://gpu-box.lan:8765/v1/session";
        let c = created("ollama:qwen2.5vl:7b", "local", "off", false);
        assert_eq!(
            line_for(&c, &none, remote),
            "screen, text and audio go to the brain at gpu-box.lan, not this computer; \
             hosted services it sends them on to: the Ollama server set in the brain's config (planner)"
        );
        assert_eq!(
            recipients_for(&c, &none, remote),
            [
                "the Ollama server set in the brain's config (planner)",
                "the brain at gpu-box.lan"
            ]
        );
        // Nothing hosted at all: still the brain's host, never "this computer".
        let fake = created("fake:demo", "local", "off", false);
        assert_eq!(
            line_for(&fake, &none, remote),
            "screen, text and audio go to the brain at gpu-box.lan, not this computer; it names no hosted service"
        );
        assert_eq!(recipients_for(&fake, &none, remote), ["the brain at gpu-box.lan"]);
        // A brain on this computer keeps its word.
        for here in [
            "ws://127.0.0.1:8765/v1/session",
            "ws://[::1]:8765/v1/session",
            "ws://localhost:8765/v1/session",
        ] {
            assert_eq!(line_for(&c, &none, here), LOCAL_LINE, "{here}");
            assert!(recipients_for(&c, &none, here).is_empty(), "{here}");
        }
    }
}
