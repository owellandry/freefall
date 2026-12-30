//! Shared, synthetic v1 session.created corpus. No model or desktop involved.
use freefall_client_core::{consent::Gate, disclosure, protocol::SessionCreated};
use serde::Deserialize;

const HERE: &str = "ws://127.0.0.1:8765/v1/session";
#[derive(Deserialize)]
struct Case {
    name: String,
    payload: SessionCreated,
    expected: Expected,
}
#[derive(Deserialize)]
struct Expected {
    block_task: bool,
    reprompt: bool,
    contains: Vec<String>,
}

#[test]
fn v1_egress_fixtures() {
    let cases = include_str!("../../../protocol/fixtures/egress-cases.json");
    for case in serde_json::from_str::<Vec<Case>>(cases).unwrap() {
        let plan = disclosure::resolve(&case.payload, &|_| None, HERE);
        assert_eq!(plan.task_allowed().is_err(), case.expected.block_task, "{}", case.name);
        assert_eq!(plan.receipt(false).is_none(), case.expected.reprompt, "{}", case.name);
        let line = plan.line();
        for label in case.expected.contains {
            assert!(line.contains(&label), "{}: {line}", case.name);
        }
        if case.payload.screen_local != Some(true) {
            assert!(line.contains("cannot confirm"), "{}: {line}", case.name);
        }
    }
}

fn plan(spec: &str) -> disclosure::Routes {
    let created = serde_json::from_value(serde_json::json!({
        "session": "fixture", "brain": "test", "provider": spec,
        "decider": "local", "stt":"off", "voice_local":false, "screen_local":true,
    }))
    .unwrap();
    disclosure::resolve(&created, &|_| None, HERE)
}

#[test]
fn legacy_name_or_preapproved_flag_cannot_authorize_new_scope_or_unpinned_routes() {
    let path = std::env::temp_dir().join(format!("freefall-egress-receipt-{}.json", std::process::id()));
    let old = r#"{"accepted":["opencode","OpenRouter"]}"#;
    std::fs::write(&path, old).unwrap();
    let mut no = Gate::new(Some(path.clone()), false, Box::new(|_, _| None));
    let mut yes = Gate::new(
        Some(path.clone()),
        true,
        Box::new(|_, _| panic!("--yes should not ask")),
    );
    let local = plan("fake:example");
    assert!(
        no.check_routes(&local, Default::default(), &mut |_| {}, &mut || {})
            .is_err()
    );
    assert_eq!(std::fs::read_to_string(&path).unwrap(), old);
    yes.check_routes(&local, Default::default(), &mut |_| {}, &mut || {})
        .unwrap();
    let receipt = std::fs::read_to_string(&path).unwrap();
    assert!(receipt.contains("full/planner/") && receipt.contains("full/safety check/"));
    assert!(
        no.check_routes(&local, Default::default(), &mut |_| {}, &mut || {})
            .is_ok()
    );
    assert!(
        no.check_routes(
            &local,
            freefall_client_core::consent::Scope {
                private: true,
                show_password_managers: false
            },
            &mut |_| {},
            &mut || {}
        )
        .is_err()
    );
    assert!(
        no.check_routes(&plan("fake:another"), Default::default(), &mut |_| {}, &mut || {})
            .is_err()
    );
    let unmasks = freefall_client_core::consent::Scope {
        private: false,
        show_password_managers: true,
    };
    assert!(no.check_routes(&local, unmasks, &mut |_| {}, &mut || {}).is_err());
    yes.check_routes(&local, unmasks, &mut |_| {}, &mut || {}).unwrap();
    assert_eq!(std::fs::read_to_string(&path).unwrap(), receipt);
    for spec in [
        "opencode:one/model",
        "opencode:two/model",
        "opencode:one/other",
        "opencode:one/bad?token=LEAK",
    ] {
        let p = plan(spec);
        assert!(
            yes.check_routes(&p, Default::default(), &mut |_| {}, &mut || {})
                .is_err()
        );
        assert!(!p.line().contains("LEAK"));
    }
    for spec in [
        "openrouter:example/model",
        "openrouter:example/other",
        " ",
        "other:example",
    ] {
        let p = plan(spec);
        yes.check_routes(&p, Default::default(), &mut |_| {}, &mut || {})
            .unwrap();
        assert!(
            no.check_routes(&p, Default::default(), &mut |_| {}, &mut || {})
                .is_err()
        );
    }
    assert_eq!(std::fs::read_to_string(&path).unwrap(), receipt);
    std::fs::remove_file(path).unwrap();
}

#[test]
fn missing_null_empty_and_blank_are_unknown_in_each_role_except_confirmed_local_voice() {
    let c = serde_json::json!({"session":"s","brain":"fixture","provider":"fake","decider":"local","stt":"off","screen_local":true});
    for field in ["provider", "decider", "stt"] {
        for value in [None, Some(serde_json::Value::Null), Some("".into()), Some("  ".into())] {
            let mut payload = c.clone();
            match value {
                None => {
                    payload.as_object_mut().unwrap().remove(field);
                }
                Some(v) => payload[field] = v,
            }
            let make = |payload| disclosure::resolve(&serde_json::from_value(payload).unwrap(), &|_| None, HERE);
            let p = make(payload.clone());
            assert!(p.receipt(false).is_none());
            assert!(p.line().contains("unknown service"), "{field}");
            if field == "stt" {
                payload["voice_local"] = true.into();
                assert!(make(payload).receipt(false).is_some());
            }
        }
    }
}
