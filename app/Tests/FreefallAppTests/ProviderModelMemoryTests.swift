import Foundation
import FreefallClient
import FreefallCore
import Testing
@testable import FreefallApp

/// Public #3438: going back to a provider selected its preselected model
/// again, so a custom Ollama tag or OpenRouter model was lost after any
/// provider switch. Each provider now keeps the model the user chose for it,
/// and only that: a model equal to the preselected one, a blank one or the
/// Demo script is not kept, and one provider's model never moves to another.

@MainActor
private func modelState(_ suite: String, provider: String, model: String?) -> (AppState, UserDefaults) {
    KeychainStore.service = "ai.freefall.provider-model-tests"  // never the real keys
    let store = UserDefaults(suiteName: suite)!  // never the real settings
    store.removePersistentDomain(forName: suite)
    // Only the two settings older builds wrote.
    store.set(provider, forKey: "provider")
    if let model { store.set(model, forKey: "model") }
    let s = AppState(store: store)
    s.applyBrainSettings = {}
    return (s, store)
}

private func preselected(_ name: String) -> String { ModelChoice.preselectedModel(provider: name) }

@MainActor
@Test func aCustomModelSurvivesAProviderSwitchAndARelaunch() {
    let suite = "ai.freefall.app.provider-model-tests.relaunch"
    let (state, store) = modelState(suite, provider: "Local", model: "fixture-vision:4b")
    defer { store.removePersistentDomain(forName: suite) }

    state.chooseModel("OpenRouter")
    #expect(state.model == preselected("OpenRouter"), "Local's tag never moves to another provider")
    state.model = "example/fixture-vision"
    state.chooseModel("Demo")
    #expect(state.providerSpec == "fake:demo")

    let reopened = AppState(store: store)
    reopened.applyBrainSettings = {}
    reopened.chooseModel("Local")
    #expect(reopened.providerSpec == "ollama:fixture-vision:4b")
    reopened.chooseModel("OpenRouter")
    #expect(reopened.providerSpec == "openrouter:example/fixture-vision")
}

@MainActor
@Test func aKeptModelResetsOnceItNoLongerApplies() {
    let suite = "ai.freefall.app.provider-model-tests.reset"
    let (state, store) = modelState(suite, provider: "Local", model: "fixture-vision:4b")
    defer { store.removePersistentDomain(forName: suite) }

    state.chooseModel("Anthropic")
    #expect(state.model == preselected("Anthropic"))
    state.chooseModel("Local")
    #expect(state.model == "fixture-vision:4b", "the custom tag is kept")

    // Set back to the preselected model: nothing is kept, so a later pick reaches it.
    state.model = preselected("Local")
    state.chooseModel("Anthropic")
    #expect(store.object(forKey: "lastModel.ollama") == nil)
    #expect(store.object(forKey: "lastModel.anthropic") == nil, "only looked at, never chosen")
    state.chooseModel("Local")
    #expect(state.model == preselected("Local"))

    // A blank field runs the default and is not kept either.
    state.model = "  \t"
    state.chooseModel("Anthropic")
    state.chooseModel("Local")
    #expect(state.model == BrainLaunch.provider(named: "Local").defaultModel)
    #expect(state.providerSpec == "ollama:" + BrainLaunch.provider(named: "Local").defaultModel)

    // The Demo model always runs its script.
    state.chooseModel("Demo")
    #expect(state.model == "demo" && store.object(forKey: "lastModel.fake") == nil)
}

@MainActor
@Test func theChatGPTPlanAndASavedKeyKeepEachProvidersModel() {
    let suite = "ai.freefall.app.provider-model-tests.plan"
    let (state, store) = modelState(suite, provider: "OpenRouter", model: "example/fixture-vision")
    defer { store.removePersistentDomain(forName: suite) }

    state.chooseModel("Local")
    state.model = "fixture-vision:4b"
    state.setUseChatGPTPlan(true)
    #expect(state.model == BrainLaunch.provider(named: ChatGPTPlan.providerName).defaultModel)
    state.setUseChatGPTPlan(false)
    #expect(state.providerSpec == "ollama:fixture-vision:4b")
    #expect(state.session == nil && !state.brain.running)

    state.chooseModel("OpenRouter")
    #expect(state.providerSpec == "openrouter:example/fixture-vision")
}

@MainActor
@Test func aSavedBlankOrPaddedModelLoadsAsTheModelTheBrainRuns() {
    let suite = "ai.freefall.app.provider-model-tests.load"
    for (saved, expected) in [("  \t", BrainLaunch.provider(named: "Local").defaultModel),
                              ("  fixture-vision:4b \n", "fixture-vision:4b")] {
        let (state, store) = modelState(suite, provider: "Local", model: saved)
        #expect(state.model == expected && state.providerSpec == "ollama:" + expected)
        store.removePersistentDomain(forName: suite)
    }
}

@MainActor
@Test func openCodeDraftsAreAtomicAndNeverAuthorizeDesktopUse() {
    let suite = "ai.freefall.app.provider-model-tests.opencode"
    let (state, store) = modelState(suite, provider: "OpenRouter", model: "fixture/router")
    defer { store.removePersistentDomain(forName: suite) }
    state.chooseModel("OpenCode")
    #expect(state.model.isEmpty)
    var applied = 0
    state.applyBrainSettings = { applied += 1 }
    #expect(!state.applyModelDraft("partial", for: "OpenCode"))
    #expect(store.string(forKey: "model") == "" && applied == 0)
    #expect(state.applyModelDraft("Route/Org/Model:v2", for: "OpenCode"))
    #expect(state.applyModelDraft("Route/Org/Model:v2", for: "OpenCode"))
    #expect(state.providerSpec == "opencode:Route/Org/Model:v2" && applied == 1)
    state.chooseModel("OpenRouter")
    #expect(state.providerSpec == "openrouter:fixture/router")
    #expect(!state.applyModelDraft("stale/edit", for: "OpenCode"))
    state.chooseModel("OpenCode")
    #expect(state.model == "Route/Org/Model:v2")
    let reopened = AppState(store: store)
    var starts = 0
    reopened.ensureBrain = { _, _ in starts += 1 }
    reopened.consent = Disclosure.Consent(accepted: Set(reopened.shownRecipients))
    reopened.connect()
    #expect(starts == 0 && reopened.session == nil && reopened.brainAccounts.isEmpty)
    #expect(reopened.brainNote == OpenCodeSelection.blocked)
    #expect(reopened.sendingText.contains("blocked") && reopened.menuBarTitle == "Sharing blocked")
    #expect(OnboardingView.manualProviders.contains { $0.value == "OpenCode" })
}

@MainActor
@Test func unknownPersistedProviderIsNotRewrittenOrStarted() {
    let suite = "ai.freefall.app.provider-model-tests.unknown"
    let (s, store) = modelState(suite, provider: "Future vendor", model: "kept")
    defer { store.removePersistentDomain(forName: suite) }
    #expect(s.provider == "Future vendor" && store.string(forKey: "provider") == "Future vendor")
    #expect(s.providerSpec.isEmpty)
    store.set(true, forKey: "providerPickedForMe")  // stale preference from an older/newer app
    var finished = false
    s.pickFirstModel { finished = true }
    #expect(finished && s.provider == "Future vendor")
    s.ensureBrain = { _, _ in Issue.record("unexpected fallback launch") }
    s.connect()
    #expect(s.session == nil && s.brainNote == OpenCodeSelection.unknownProvider)
}

@Test func catalogOnlyAcceptsExactUniqueVisionPairs() {
    let pair = "Fixture/vision"
    let raw = #"{"vendor":"opencode","models":[{"id":"Fixture/vision","vision":true}]}"#
    #expect(OpenCodeMetadata.result(Data(raw.utf8), pair: pair)?.contains("Exact pair listed") == true)
    #expect(OpenCodeMetadata.result(Data(raw.utf8), pair: "fixture/vision")?.contains("not listed") == true)
    #expect(OpenCodeMetadata.result(Data(raw.replacingOccurrences(of: "opencode", with: "openrouter").utf8), pair: pair) == nil)
    #expect(OpenCodeMetadata.result(Data(repeating: 0, count: OpenCodeMetadata.limit + 1), pair: pair) == nil)
}
