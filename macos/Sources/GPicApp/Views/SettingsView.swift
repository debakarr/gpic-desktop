import AppKit
import GPicCore
import SwiftUI

struct SettingsView: View {
    @Environment(AppState.self) private var appState

    var body: some View {
        TabView {
            GeneralSettingsTab()
                .environment(appState)
                .tabItem {
                    Label("General", systemImage: "gearshape")
                }

            AccountsSettingsTab()
                .environment(appState)
                .tabItem {
                    Label("Accounts", systemImage: "person.crop.circle")
                }

            AboutSettingsTab()
                .environment(appState)
                .tabItem {
                    Label("About", systemImage: "info.circle")
                }
        }
        .frame(width: 540, height: 440)
    }
}

// MARK: - General Settings Tab

private struct GeneralSettingsTab: View {
    @Environment(AppState.self) private var appState

    @State private var defaultAccount = ""
    @State private var defaultQuality: UploadQuality = .original
    @State private var defaultThreads = 0
    @State private var defaultRecursive = false
    @State private var defaultProxy = ""
    @State private var defaultDeletePolicy: DeletePolicyMode = .keep
    @State private var cliOverridePath = ""
    @State private var syncedOnce = false

    var body: some View {
        Form {
            Section("Upload Defaults (Persisted in gpic config)") {
                Picker("Default Account", selection: $defaultAccount) {
                    Text("Active Account").tag("")
                    ForEach(appState.accounts) { acct in
                        Text(acct.email).tag(acct.email)
                    }
                }
                .onChange(of: defaultAccount) { _, newValue in
                    guard syncedOnce, !newValue.isEmpty else { return }
                    Task { await appState.updateConfig(key: "account", value: newValue) }
                }

                Picker("Default Quality", selection: $defaultQuality) {
                    ForEach(UploadQuality.allCases) { q in
                        Text(q.displayName).tag(q)
                    }
                }
                .onChange(of: defaultQuality) { _, newValue in
                    guard syncedOnce else { return }
                    Task { await appState.updateConfig(key: "quality", value: newValue.rawValue) }
                }

                HStack {
                    Text("Default Threads")
                    Spacer()
                    Stepper(value: $defaultThreads, in: 0...32) {
                        Text(defaultThreads == 0 ? "Auto (0)" : "\(defaultThreads)")
                            .monospacedDigit()
                            .frame(width: 64, alignment: .trailing)
                    }
                    .onChange(of: defaultThreads) { _, newValue in
                        guard syncedOnce else { return }
                        Task { await appState.updateConfig(key: "threads", value: "\(newValue)") }
                    }
                }

                Toggle("Include Subfolders by Default", isOn: $defaultRecursive)
                    .onChange(of: defaultRecursive) { _, newValue in
                        guard syncedOnce else { return }
                        Task { await appState.updateConfig(key: "recursive", value: newValue ? "true" : "false") }
                    }

                Picker("Default Delete Policy", selection: $defaultDeletePolicy) {
                    Text("Keep Local Files").tag(DeletePolicyMode.keep)
                    Text("Delete After Verified Upload").tag(DeletePolicyMode.deleteVerified)
                }
                .onChange(of: defaultDeletePolicy) { _, newValue in
                    guard syncedOnce else { return }
                    Task { await appState.updateConfig(key: "delete", value: newValue.rawValue) }
                }

                HStack(spacing: DesignSpacing.sm) {
                    TextField("Proxy URL (http:// or socks5://)", text: $defaultProxy)
                        .textFieldStyle(.roundedBorder)
                    Button("Save") {
                        Task { await appState.updateConfig(key: "proxy", value: defaultProxy) }
                    }
                    .buttonStyle(.bordered)
                }
            }

            Section("CLI Runtime") {
                HStack(spacing: DesignSpacing.sm) {
                    TextField("Custom gpic path (blank = auto-detect)", text: $cliOverridePath)
                        .textFieldStyle(.roundedBorder)
                    Button("Browse…") {
                        browseForCLI()
                    }
                    .buttonStyle(.bordered)
                    Button("Apply") {
                        Task { await appState.updateCustomCLIPath(cliOverridePath) }
                    }
                    .buttonStyle(.borderedProminent)
                }

                LabeledContent("Resolved Executable") {
                    Text(appState.resolvedCLIPath.isEmpty ? "Auto" : appState.resolvedCLIPath)
                        .font(DesignFont.monoCaption)
                        .foregroundStyle(.secondary)
                        .lineLimit(1)
                        .truncationMode(.middle)
                }

                if let configPath = appState.configShow?.configPath, !configPath.isEmpty {
                    LabeledContent("Config File") {
                        HStack(spacing: DesignSpacing.xs) {
                            Text(configPath)
                                .font(DesignFont.monoCaption)
                                .foregroundStyle(.secondary)
                                .lineLimit(1)
                                .truncationMode(.middle)
                            Button("Reveal") {
                                appState.revealInFinder(path: configPath)
                            }
                            .buttonStyle(.bordered)
                            .controlSize(.mini)
                        }
                    }
                }
            }
        }
        .formStyle(.grouped)
        .onAppear {
            syncFromState()
        }
    }

    private func syncFromState() {
        syncedOnce = false
        if let values = appState.configShow?.values {
            defaultAccount = values.account
            defaultQuality = values.uploadQuality
            defaultThreads = max(0, min(32, values.threads))
            defaultRecursive = values.recursive
            defaultProxy = SecretRedactor.redact(values.proxy)
            defaultDeletePolicy = values.deletePolicy
        }
        cliOverridePath = appState.customCLIPath
        DispatchQueue.main.async {
            syncedOnce = true
        }
    }

    private func browseForCLI() {
        let panel = NSOpenPanel()
        panel.title = "Select gpic Executable"
        panel.canChooseFiles = true
        panel.canChooseDirectories = false
        panel.allowsMultipleSelection = false
        panel.showsHiddenFiles = true
        if panel.runModal() == .OK, let url = panel.url {
            cliOverridePath = url.path
            Task { await appState.updateCustomCLIPath(url.path) }
        }
    }
}

// MARK: - Accounts Summary Tab

private struct AccountsSettingsTab: View {
    @Environment(AppState.self) private var appState

    var body: some View {
        VStack(alignment: .leading, spacing: DesignSpacing.md) {
            HStack {
                Text("Saved Accounts")
                    .font(DesignFont.headline)
                Spacer()
                Button("Manage in Main Window") {
                    appState.selectedSection = .accounts
                    NSApp.activate()
                }
                .buttonStyle(.bordered)
                .controlSize(.small)
            }

            if appState.accounts.isEmpty {
                ContentUnavailableView(
                    "No Accounts",
                    systemImage: "person.crop.circle.badge.exclamationmark",
                    description: Text("Add a 'photos.native' account in the Accounts section.")
                )
            } else {
                List(appState.accounts) { account in
                    HStack {
                        VStack(alignment: .leading, spacing: 2) {
                            Text(account.email)
                                .font(DesignFont.body.weight(account.active ? .semibold : .regular))
                            Text("Last used: \(TimestampFormat.relativeOrShort(account.lastUsed))")
                                .font(DesignFont.caption)
                                .foregroundStyle(.secondary)
                        }
                        Spacer()
                        StatusBadge(
                            label: account.shortService,
                            tone: account.isPhotosNativeValid ? .success : .error
                        )
                        if account.active {
                            StatusBadge(label: "Active", tone: .info)
                        }
                    }
                    .padding(.vertical, 2)
                }
                .listStyle(.inset)
            }
        }
        .padding(DesignSpacing.lg)
    }
}

// MARK: - About Tab

private struct AboutSettingsTab: View {
    @Environment(AppState.self) private var appState

    var body: some View {
        VStack(spacing: DesignSpacing.lg) {
            Image(systemName: "photo.on.rectangle.angled")
                .font(.system(size: 44, weight: .semibold))
                .foregroundStyle(Color.accentColor)
                .padding(.top, DesignSpacing.sm)

            VStack(spacing: 4) {
                Text("GPic for macOS")
                    .font(DesignFont.title2)
                Text("Version \(appState.cliVersion) · Native SwiftUI + AppKit Companion")
                    .font(DesignFont.callout)
                    .monospacedDigit()
                    .foregroundStyle(.secondary)
            }

            Text("Uploads photos, RAW files, and videos to Google Photos via the shared gpic-core protocol contract, powered directly by the local gpic CLI.")
                .font(DesignFont.callout)
                .foregroundStyle(.secondary)
                .multilineTextAlignment(.center)
                .frame(maxWidth: 400)

            HStack(spacing: DesignSpacing.md) {
                if let desktopURL = URL(string: "https://github.com/debakarr/gpic-desktop") {
                    Link(destination: desktopURL) {
                        Label("gpic-desktop (CLI / TUI)", systemImage: "terminal")
                    }
                    .buttonStyle(.bordered)
                }

                if let coreURL = URL(string: "https://github.com/debakarr/gpic-core") {
                    Link(destination: coreURL) {
                        Label("gpic-core Contract", systemImage: "doc.text")
                    }
                    .buttonStyle(.bordered)
                }
            }

            Spacer()
        }
        .padding(DesignSpacing.xl)
        .frame(maxWidth: .infinity, maxHeight: .infinity)
    }
}
