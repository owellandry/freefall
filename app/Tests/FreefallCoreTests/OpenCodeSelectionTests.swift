import Foundation
import Testing
@testable import FreefallCore

@Suite struct OpenCodeSelectionTests {
    @Test func selectorIsExactAndOptional() {
        #expect(BrainLaunch.providers.first?.name == "OpenRouter")
        #expect(BrainLaunch.spec(provider: "OpenCode", model: "Route/Org/Model:v2") == "opencode:Route/Org/Model:v2")
        for bad in ["", "/", "/id", "p/", "p/a/", "p//b", " p/id", "p/ x", "p/id#variant", "p/id\u{200B}", "p/\u{E000}"] {
            #expect(!OpenCodeSelection.validPair(bad))
            #expect(BrainLaunch.spec(provider: "OpenCode", model: bad).isEmpty)
        }
        #expect(OpenCodeSelection.validPair("p/" + String(repeating: "x", count: 245)))
        #expect(!OpenCodeSelection.validPair("p/" + String(repeating: "x", count: 246)))
        #expect(BrainLaunch.spec(provider: "missing", model: "org/model").isEmpty)
        #expect(ModelChoice.needsRealModel(provider: "OpenCode", keySaved: { _ in true }))
        #expect(BrainLaunch.knownProvider(named: "missing") == nil)
        #expect(!BrainLaunch.keyAccounts.contains("OPENCODE_PASSWORD"))
        #expect(BrainLaunch.childEnvironment(base: ["OPENCODE_PASSWORD": "fixture"], keys: [:])["OPENCODE_PASSWORD"] == nil)
    }

    @Test func endpointNeverLeaksRejectedInputAndIsNotTheBrainURL() {
        #expect(OpenCodeSelection.endpoint(nil) == "http://127.0.0.1:4096")
        #expect(OpenCodeSelection.endpoint("http://127.4.5.6:80/") == "http://127.4.5.6")
        #expect(OpenCodeSelection.endpoint("https://[::1]:4096/") == "https://[::1]:4096")
        for bad in ["http://localhost:4096", "http://127.0.0.999", "http://127.0.0.1:0",
                    "http://127.0.0.1:65536", "http://127.0.0.1/path", "http://127.0.0.1?",
                    "http://127.0.0.1#", "https://user:secret@127.0.0.1", "http://[::2]",
                    "ws://127.0.0.1:8765/v1/session", "https://other.example"] {
            #expect(OpenCodeSelection.endpoint(bad) == nil)
        }
    }

    @Test func theLocalRelayDoesNotCertifyTheUpstream() {
        let r = OpenCodeSelection.route("ollama/model")
        #expect(r.contains("upstream unverified") && r.contains("ollama/model"))
        #expect(Disclosure.notesRecipient(provider: "OpenCode", model: "ollama/model", localBaseURL: nil) == r)
        #expect(Disclosure.screenRecipient(spec: "opencode:ollama/model", screenLocal: true) == r)
        #expect(BrainLaunch.localPullHint(model: "m:cloud").contains("Ollama's cloud"))
        #expect(!BrainLaunch.localPullHint(model: "m:cloud").contains("ollama pull"))
        #expect(BrainLaunch.localPullHint(model: "m", baseURL: "http://compute.example:11434").contains("compute.example"))
    }

    /// The Rust client and the Swift client consume the same handshakes.
    @Test func wireParityFixtures() throws {
        struct Case: Decodable {
            struct Expected: Decodable { let block_task: Bool; let reprompt: Bool; let contains: [String] }
            let name: String
            let payload: SessionCreated
            let expected: Expected
        }
        var root = URL(fileURLWithPath: #filePath)
        for _ in 0..<4 { root.deleteLastPathComponent() }
        let data = try Data(contentsOf: root.appendingPathComponent("protocol/fixtures/egress-cases.json"))
        let cases = try JSONDecoder().decode([Case].self, from: data)
        #expect(!cases.isEmpty)
        for row in cases {
            let c = row.payload
            let blocked = OpenCodeSelection.reportProblem(c) != nil
            let routes = [c.provider, c.decider, c.stt].compactMap { $0 }
                .flatMap { Disclosure.halves($0) }
                .compactMap { Disclosure.screenRecipient(spec: $0, screenLocal: c.screen_local) }
            let unknown = Disclosure.unidentifiedRecipient(c, screenLocal: c.screen_local)
            #expect(blocked == row.expected.block_task, "\(row.name)")
            #expect((blocked || unknown != nil || !routes.isEmpty) == row.expected.reprompt, "\(row.name)")
            for word in row.expected.contains { #expect(routes.joined().contains(word), "\(row.name): \(word)") }
        }
    }
}
