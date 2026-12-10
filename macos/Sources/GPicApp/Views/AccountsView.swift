import GPicCore
import SwiftUI

struct AccountsView: View {
    @Environment(AppState.self) private var appState

    @State private var accountPendingRemoval: CredentialSummary?

    var body: some View {
        VStack(spacing: 0) {
            accountsHeader
            Divider()

            if appState.isLoadingAccounts && appState.accounts.isEmpty {
                VStack(spacing: DesignSpacing.md) {
                    ProgressView()
                    Text("Loading saved credentials…")
                        .font(DesignFont.callout)
                        .foregroundStyle(.secondary)
                }
                .frame(maxWidth: .infinity, maxHeight: .infinity)
            } else if appState.accounts.isEmpty {
                ContentUnavailableView {
                    Label("No Google Photos Accounts", systemImage: "person.crop.circle.badge.plus")
                        .font(DesignFont.title2)
                } description: {
                    Text("Add a 'photos.native' auth string captured from Android via adb logcat. Credentials are piped over stdin and never shown or logged.")
                        .font(DesignFont.callout)
                        .foregroundStyle(.secondary)
                        .frame(maxWidth: 420)
                } actions: {
                    Button {
                        appState.showAddAccountSheet = true
                    } label: {
                        Label("Add Account…", systemImage: "plus")
                    }
                    .buttonStyle(.borderedProminent)
                    .controlSize(.large)
                }
                .frame(maxWidth: .infinity, maxHeight: .infinity)
            } else {
                ScrollView {
                    VStack(alignment: .leading, spacing: DesignSpacing.md) {
                        ForEach(appState.accounts) { account in
                            accountCard(account)
                        }
                    }
                    .padding(DesignSpacing.xl)
                }
            }
        }
        .background(DesignColors.contentCanvas)
        .sheet(isPresented: Bindable(appState).showAddAccountSheet) {
            AddAccountSheet()
                .environment(appState)
        }
        .alert(
            "Remove Account?",
            isPresented: Binding(
                get: { accountPendingRemoval != nil },
                set: { if !$0 { accountPendingRemoval = nil } }
            ),
            presenting: accountPendingRemoval
        ) { account in
            Button("Cancel", role: .cancel) {
                accountPendingRemoval = nil
            }
            .keyboardShortcut(.defaultAction)

            Button("Remove", role: .destructive) {
                let email = account.email
                accountPendingRemoval = nil
                Task { await appState.removeAccount(email: email) }
            }
        } message: { account in
            Text("Remove stored credentials for \(account.email) from gpic? Your Google Photos library will not be affected.")
        }
    }

    private var accountsHeader: some View {
        HStack(spacing: DesignSpacing.md) {
            VStack(alignment: .leading, spacing: 2) {
                Text("Google Photos Accounts")
                    .font(DesignFont.title3)
                Text("Manage 'photos.native' credentials stored securely by gpic.")
                    .font(DesignFont.footnote)
                    .foregroundStyle(.secondary)
            }

            Spacer()

            Button {
                Task { await appState.refreshAccounts() }
            } label: {
                Label("Refresh", systemImage: "arrow.clockwise")
            }
            .buttonStyle(.bordered)

            Button {
                appState.showAddAccountSheet = true
            } label: {
                Label("Add Account…", systemImage: "plus")
            }
            .buttonStyle(.borderedProminent)
        }
        .padding(.horizontal, DesignSpacing.xl)
        .padding(.vertical, DesignSpacing.md)
        .background(DesignColors.windowBackground.opacity(0.6))
    }

    private func accountCard(_ account: CredentialSummary) -> some View {
        HStack(alignment: .center, spacing: DesignSpacing.md) {
            ZStack {
                Circle()
                    .fill(account.isPhotosNativeValid ? Color.green.opacity(0.14) : Color.red.opacity(0.14))
                    .frame(width: 40, height: 40)
                Image(systemName: account.isPhotosNativeValid ? "person.crop.circle.fill" : "exclamationmark.shield.fill")
                    .font(.title3)
                    .foregroundStyle(account.isPhotosNativeValid ? Color.green : Color.red)
            }

            VStack(alignment: .leading, spacing: 4) {
                HStack(spacing: DesignSpacing.sm) {
                    Text(account.email)
                        .font(DesignFont.headline)

                    if account.active {
                        StatusBadge(label: "Active", tone: .info, icon: "star.fill")
                    }

                    StatusBadge(
                        label: account.shortService,
                        tone: account.isPhotosNativeValid ? .success : .error,
                        icon: account.isPhotosNativeValid ? "checkmark.seal.fill" : "xmark.octagon.fill"
                    )
                }

                HStack(spacing: DesignSpacing.md) {
                    Label(
                        account.tokenPresent ? "Token stored" : "Token missing",
                        systemImage: account.tokenPresent ? "key.fill" : "key.slash"
                    )
                    .foregroundStyle(account.tokenPresent ? Color.secondary : Color.red)

                    Text("·")
                        .foregroundStyle(.tertiary)

                    Text("Last used: \(TimestampFormat.relativeOrShort(account.lastUsed))")
                        .foregroundStyle(.secondary)
                }
                .font(DesignFont.footnote)

                if !account.isPhotosNativeValid {
                    Text("Invalid service scope. Re-add this account using an auth line matching 'photos.native' (never 'userinfo.profile').")
                        .font(DesignFont.caption)
                        .foregroundStyle(.red)
                }
            }

            Spacer()

            HStack(spacing: DesignSpacing.sm) {
                if !account.active {
                    Button("Set Active") {
                        Task { await appState.setActiveAccount(email: account.email) }
                    }
                    .buttonStyle(.bordered)
                    .disabled(!account.isPhotosNativeValid)
                }

                Button("Remove…", role: .destructive) {
                    accountPendingRemoval = account
                }
                .buttonStyle(.bordered)
            }
        }
        .gpicCard(radius: DesignRadius.card, prominent: true, padding: DesignSpacing.lg)
    }
}

// MARK: - Add Account Sheet

struct AddAccountSheet: View {
    @Environment(AppState.self) private var appState
    @Environment(\.dismiss) private var dismiss

    @State private var authString = ""
    @State private var isSubmitting = false
    @State private var submitError: String?

    private let captureCommand = "adb logcat | grep photos.native"

    private var validation: AuthLineValidationResult {
        AuthLineValidator.validate(authString)
    }

    var body: some View {
        VStack(alignment: .leading, spacing: DesignSpacing.lg) {
            HStack {
                VStack(alignment: .leading, spacing: 2) {
                    Text("Add Google Photos Account")
                        .font(DesignFont.title2)
                    Text("Paste the full 'photos.native' auth line captured from Android.")
                        .font(DesignFont.callout)
                        .foregroundStyle(.secondary)
                }
                Spacer()
                Button {
                    dismiss()
                } label: {
                    Image(systemName: "xmark.circle.fill")
                        .font(.title3)
                        .foregroundStyle(.secondary)
                }
                .buttonStyle(.plain)
                .accessibilityLabel("Close")
            }

            // Capture Instruction
            VStack(alignment: .leading, spacing: DesignSpacing.xs) {
                Text("1. Capture the auth string from an Android device with Google Photos:")
                    .font(DesignFont.subheadline)

                HStack(spacing: DesignSpacing.sm) {
                    Text(captureCommand)
                        .font(DesignFont.monoDetail)
                        .foregroundStyle(.primary)
                        .textSelection(.enabled)
                    Spacer()
                    Button {
                        appState.copyToPasteboard(captureCommand, toastMessage: "Copied adb capture command")
                    } label: {
                        Label("Copy", systemImage: "doc.on.doc")
                    }
                    .buttonStyle(.bordered)
                    .controlSize(.small)
                }
                .padding(DesignSpacing.sm)
                .background(DesignColors.controlFill, in: RoundedRectangle(cornerRadius: DesignRadius.control))
                .overlay(
                    RoundedRectangle(cornerRadius: DesignRadius.control)
                        .strokeBorder(DesignColors.hairline, lineWidth: 1)
                )
            }

            // Masked Input
            VStack(alignment: .leading, spacing: DesignSpacing.xs) {
                Text("2. Paste the full auth string (masked — piped via stdin only):")
                    .font(DesignFont.subheadline)

                SecureField("androidId=…&Email=…&Token=…&service=…photos.native…", text: $authString)
                    .textFieldStyle(.roundedBorder)
                    .accessibilityLabel("Google Photos auth string")
            }

            // Live Validation Feedback (Never exposes Token or androidId values)
            if !authString.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
                validationSummaryCard
            }

            if let submitError {
                HStack(spacing: DesignSpacing.sm) {
                    Image(systemName: "xmark.octagon.fill")
                        .foregroundStyle(.red)
                    Text(submitError)
                        .font(DesignFont.footnote)
                        .foregroundStyle(.red)
                }
            }

            Divider()

            HStack {
                Text("Secrets are never written to CLI arguments or logs.")
                    .font(DesignFont.caption)
                    .foregroundStyle(.secondary)
                Spacer()
                Button("Cancel") {
                    authString = ""
                    dismiss()
                }
                .keyboardShortcut(.cancelAction)

                Button {
                    submit()
                } label: {
                    if isSubmitting {
                        ProgressView()
                            .controlSize(.small)
                    } else {
                        Text("Save Account")
                    }
                }
                .buttonStyle(.borderedProminent)
                .disabled(!validation.isValid || isSubmitting)
                .keyboardShortcut(.defaultAction)
            }
        }
        .padding(DesignSpacing.xl)
        .frame(width: 500)
    }

    private var validationSummaryCard: some View {
        VStack(alignment: .leading, spacing: DesignSpacing.sm) {
            HStack(spacing: DesignSpacing.sm) {
                Image(systemName: validation.isValid ? "checkmark.shield.fill" : "exclamationmark.shield.fill")
                    .foregroundStyle(validation.isValid ? .green : .red)
                Text(validation.message)
                    .font(DesignFont.callout.weight(.medium))
                    .foregroundStyle(validation.isValid ? .green : .red)
            }

            HStack(spacing: DesignSpacing.md) {
                validationChip(
                    label: validation.email ?? "No Email",
                    ok: validation.email != nil
                )
                validationChip(
                    label: validation.hasAndroidId ? "androidId OK" : "androidId missing",
                    ok: validation.hasAndroidId
                )
                validationChip(
                    label: validation.hasToken ? "Token OK" : "Token missing",
                    ok: validation.hasToken
                )
                validationChip(
                    label: validation.shortService,
                    ok: validation.isValid && !validation.isUserInfoProfile
                )
            }
        }
        .padding(DesignSpacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(
            RoundedRectangle(cornerRadius: DesignRadius.card, style: .continuous)
                .fill(validation.isValid ? Color.green.opacity(0.08) : DesignColors.dangerFill)
        )
        .overlay(
            RoundedRectangle(cornerRadius: DesignRadius.card, style: .continuous)
                .strokeBorder(validation.isValid ? Color.green.opacity(0.28) : DesignColors.dangerBorder, lineWidth: 1)
        )
    }

    private func validationChip(label: String, ok: Bool) -> some View {
        HStack(spacing: 4) {
            Image(systemName: ok ? "checkmark.circle.fill" : "xmark.circle.fill")
                .font(.caption2)
            Text(label)
                .font(DesignFont.caption)
                .lineLimit(1)
        }
        .foregroundStyle(ok ? .green : .red)
    }

    private func submit() {
        guard validation.isValid, !isSubmitting else { return }
        let payload = authString.trimmingCharacters(in: .whitespacesAndNewlines)
        isSubmitting = true
        submitError = nil

        Task {
            do {
                try await appState.addAccount(authString: payload)
                authString = ""
                isSubmitting = false
                dismiss()
            } catch {
                submitError = SecretRedactor.redact(error.localizedDescription)
                isSubmitting = false
            }
        }
    }
}
