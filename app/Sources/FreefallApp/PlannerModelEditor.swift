import Darwin
import Foundation
import FreefallClient
import FreefallCore
import SwiftUI

/// Used in both setup surfaces. Only Apply or Return changes persistent state.
struct PlannerModelEditor: View {
    @ObservedObject var state: AppState
    let width: CGFloat
    @ViewState private var draft = ""
    @ViewState private var provider = ""

    private func reset() { provider = state.provider; draft = state.model }
    private var valid: Bool {
        provider == state.provider && (BrainLaunch.provider(named: provider).vendor != "opencode" || OpenCodeSelection.validPair(draft))
    }
    private func apply() {
        if valid, state.applyModelDraft(draft, for: provider) { reset() }
    }
    var body: some View {
        HStack {
            TextField(provider == OpenCodeSelection.providerName ? "providerID/modelID" : "Model", text: $draft)
                .textFieldStyle(.roundedBorder).font(.system(.body, design: .monospaced)).frame(width: width)
                .accessibilityLabel("Model name").onSubmit(apply)
                .onExitCommand { reset() }
            Button("Apply", action: apply).disabled(!valid || draft == state.model)
        }
        .onAppear { reset() }
        .onChange(of: state.provider) { _, _ in reset() }
        .onChange(of: state.model) { _, _ in reset() }
    }
}

/// Query the installed brain's sanitized catalog, never a second implementation
/// of OpenCode's protocol. Do not run uv (which could fetch packages), open a
/// personal agent session, or collect raw provider responses or error text.
enum OpenCodeMetadata {
    struct Catalog: Decodable {
        struct Row: Decodable { let id: String; let vision: Bool }
        let vendor: String
        let models: [Row]
    }

    static let arguments = ["-m", "freefall.cli", "models", "--provider", "opencode", "--vision", "--json"]
    static let limit = 256 * 1024
    static func result(_ data: Data, pair: String) -> String? {
        guard OpenCodeSelection.validPair(pair), data.count <= limit,
              let cat = try? JSONDecoder().decode(Catalog.self, from: data), cat.vendor == "opencode",
              cat.models.count <= 4096, cat.models.allSatisfy({ OpenCodeSelection.validPair($0.id) }) else { return nil }
        let match = cat.models.filter { $0.id.utf8.elementsEqual(pair.utf8) }
        guard match.count <= 1 else { return nil }
        return match.first?.vision == true
            ? "Exact pair listed with image input. This is metadata only; desktop use is still blocked."
            : "This exact pair was not listed with image input. Desktop use is blocked."
    }

    /// Called off the main thread. Pin the reviewed endpoint and forward only
    /// the server password, if supplied, not API credentials from the app.
    static func check(pair: String, endpoint: String) -> String {
        let failed = "Metadata unavailable. Check the server version (2.7.0), endpoint and server authentication."
        guard OpenCodeSelection.validPair(pair), OpenCodeSelection.endpoint(endpoint) == endpoint else { return failed }
        guard let cmd = try? BrainLaunch.pythonCommand(arguments, install: BrainProcess.readInstall(),
                  bundlePath: Bundle.main.bundleURL.path, uvCandidates: [],
                  exists: { FileManager.default.fileExists(atPath: $0) }) else { return BrainLaunch.notInstalledMessage }
        let p = Process(), pipe = Pipe()
        p.executableURL = URL(fileURLWithPath: cmd.executable)
        p.arguments = (cmd.arguments.contains("-I") ? [] : ["-I"]) + cmd.arguments
        p.environment = ProcessInfo.processInfo.environment.filter {
            ["PATH", "HOME", "LANG", "TMPDIR", "XDG_CONFIG_HOME", "OPENCODE_PASSWORD",
             "FREEFALL_OPENCODE_AUTH_ORIGIN", "FREEFALL_OPENCODE_CA_FILE"].contains($0.key)
        }.merging(["FREEFALL_OPENCODE_BASE_URL": endpoint]) { _, pin in pin }
        p.standardInput = FileHandle.nullDevice
        p.standardError = FileHandle.nullDevice
        p.standardOutput = pipe
        do { try p.run() } catch { return failed }
        let read = pipe.fileHandleForReading
        defer { try? read.close() }
        // A silent/hung helper must not block on a read or leave a subprocess.
        guard fcntl(read.fileDescriptor, F_SETFL, O_NONBLOCK) != -1 else {
            if p.isRunning { _ = kill(p.processIdentifier, SIGKILL) }
            p.waitUntilExit()
            return failed
        }
        let deadline = ProcessInfo.processInfo.systemUptime + 8
        var data = Data(), eof = false
        repeat {
            switch PipeRead.next(read) {
            case .data(let chunk): data.append(chunk)
            case .end: eof = true
            case .notYet: break
            }
            if data.count > limit || ProcessInfo.processInfo.systemUptime >= deadline {
                if p.isRunning { _ = kill(p.processIdentifier, SIGKILL) }
                p.waitUntilExit()
                return failed
            }
            if !eof || p.isRunning { Thread.sleep(forTimeInterval: 0.01) }
        } while !eof || p.isRunning
        p.waitUntilExit()
        guard p.terminationStatus == 0 else { return failed }
        return result(data, pair: pair) ?? failed
    }
}

struct OpenCodeDiagnostic: View {
    @ObservedObject var state: AppState
    @ViewState private var answer: String?
    @ViewState private var request: UUID?
    @ViewState private var reading = false
    private var endpoint: String? { OpenCodeSelection.endpoint(state.brainBaseURL(vendor: "opencode")) }
    private var own: Bool { state.autoStartBrain && BrainLaunch.localEndpoint(state.brainURL) != nil }
    private func reset() { request = nil; reading = false; answer = nil }
    private func inspect() {
        guard own, let endpoint, OpenCodeSelection.validPair(state.model) else { return }
        let token = UUID(), pair = state.model
        request = token; reading = true; answer = nil
        DispatchQueue.global(qos: .userInitiated).async {
            let note = OpenCodeMetadata.check(pair: pair, endpoint: endpoint)
            DispatchQueue.main.async {
                guard request == token, own, state.provider == OpenCodeSelection.providerName,
                      state.model == pair, self.endpoint == endpoint else { return }
                reading = false; answer = note
            }
        }
    }
    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            Text(OpenCodeSelection.blocked)
            Text("Model: enter the exact providerID/modelID. OpenCode owns model credentials. Authenticated metadata requires HTTPS with a dedicated CA (FREEFALL_OPENCODE_CA_FILE), a matching FREEFALL_OPENCODE_AUTH_ORIGIN and the server password (OPENCODE_PASSWORD), not a model API key.")
            if own {
                Text(endpoint.map { "OpenCode server: " + $0 } ?? "Invalid OpenCode endpoint. Use a numeric loopback origin without credentials, path, query or fragment.")
                Text("Set FREEFALL_OPENCODE_BASE_URL or [base_urls].opencode in the brain config. This is not the Freefall brain URL.")
                Button(reading ? "Checking metadata…" : "Check model metadata", action: inspect)
                    .disabled(reading || endpoint == nil || !OpenCodeSelection.validPair(state.model))
                if let answer { Text(answer) }
            } else {
                Text("This app does not manage that brain. Configure and check the route on the brain’s machine; no local catalog is queried.")
            }
            Text("Synthetic fixture (no desktop or model service): " + OpenCodeSelection.fixtureCommand)
                .textSelection(.enabled)
            Text("No benchmark for this OpenCode route.")
        }.font(.callout)
        .onChange(of: state.model) { _, _ in reset() }
        .onChange(of: state.brainURL) { _, _ in reset() }
        .onChange(of: state.autoStartBrain) { _, _ in reset() }
        .onDisappear { reset() }
    }
}
