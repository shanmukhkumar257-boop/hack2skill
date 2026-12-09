import React, { useEffect, useRef, useState } from "react";
import { CheckCircle2, Eye, EyeOff, KeyRound, MailSearch, X } from "lucide-react";
import { api } from "../services/api";
import type {
  ForgotEmailResponse,
  ForgotPasswordRequestResponse,
} from "../types";
import { useModalAccessibility } from "../utils/focusTrap";

interface FindEmailModalProps {
  isOpen: boolean;
  onClose: () => void;
  onUseIdentifier: (identifier: string) => void;
}

export const FindEmailModal: React.FC<FindEmailModalProps> = ({
  isOpen,
  onClose,
  onUseIdentifier,
}) => {
  const dialogRef = useRef<HTMLDivElement>(null);
  const [rollNumber, setRollNumber] = useState("");
  const [fullName, setFullName] = useState("");
  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [result, setResult] = useState<ForgotEmailResponse | null>(null);

  useModalAccessibility(isOpen, dialogRef, onClose);

  useEffect(() => {
    if (!isOpen) return;
    setErrorMsg(null);
    setResult(null);
  }, [isOpen]);

  if (!isOpen) return null;

  const handleLookup = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setErrorMsg(null);
    setResult(null);

    if (rollNumber.trim().length < 3 || fullName.trim().length < 2) {
      setErrorMsg("Please enter both your Registration / Roll Number and Full Name.");
      return;
    }

    setLoading(true);
    try {
      const res = await api.forgotEmail({
        roll_number: rollNumber.trim(),
        full_name: fullName.trim(),
      });
      setResult(res);
    } catch (err) {
      setErrorMsg(
        err instanceof Error
          ? err.message
          : "No matching student record found."
      );
    } finally {
      setLoading(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/70 p-4 backdrop-blur-sm"
      role="presentation"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby="find-email-modal-title"
        tabIndex={-1}
        className="w-full max-w-md overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-2xl focus:outline-none"
      >
        <div className="flex items-center justify-between border-b border-slate-200 px-5 py-3.5">
          <div className="flex items-center gap-2">
            <MailSearch className="h-4 w-4 text-emerald-700" aria-hidden="true" />
            <h2 id="find-email-modal-title" className="text-sm font-semibold text-slate-900">
              Find Registered Email
            </h2>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close find registered email dialog"
            className="inline-flex items-center gap-1 rounded-lg px-2 py-1 text-xs font-semibold text-slate-700 hover:bg-slate-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-slate-900"
          >
            <X className="h-4 w-4" aria-hidden="true" />
            <span>Close</span>
          </button>
        </div>

        <form onSubmit={handleLookup} className="space-y-4 p-5" noValidate>
          <p className="text-xs text-slate-600">
            Enter your Registration / Roll Number and Full Name to look up the email address linked to your student account.
          </p>

          <div>
            <label
              htmlFor="recover-roll"
              className="mb-1.5 block text-xs font-semibold text-slate-800"
            >
              Registration / Roll Number
            </label>
            <input
              id="recover-roll"
              type="text"
              required
              value={rollNumber}
              onChange={(e) => setRollNumber(e.target.value)}
              placeholder="e.g., 2024CS1048"
              className="w-full rounded-xl border border-slate-300 bg-slate-50 px-3 py-2 text-sm uppercase text-slate-900 placeholder:normal-case placeholder:text-slate-500 focus:border-slate-900 focus:bg-white focus:outline-none focus:ring-2 focus:ring-slate-900/20"
            />
          </div>

          <div>
            <label
              htmlFor="recover-full-name"
              className="mb-1.5 block text-xs font-semibold text-slate-800"
            >
              Full Name
            </label>
            <input
              id="recover-full-name"
              type="text"
              required
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              placeholder="e.g., Ananya Kulkarni"
              className="w-full rounded-xl border border-slate-300 bg-slate-50 px-3 py-2 text-sm text-slate-900 placeholder:text-slate-500 focus:border-slate-900 focus:bg-white focus:outline-none focus:ring-2 focus:ring-slate-900/20"
            />
          </div>

          {errorMsg && (
            <div
              role="alert"
              className="rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-xs font-medium text-rose-800"
            >
              {errorMsg}
            </div>
          )}

          <div aria-live="polite">
            {result && (
              <div className="space-y-3 rounded-xl border border-emerald-300 bg-emerald-50 p-4">
                <div className="flex items-start gap-2 text-xs font-semibold text-emerald-950">
                  <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-700" aria-hidden="true" />
                  <div>
                    <p>Registered Email Found</p>
                    <p className="mt-1 font-mono text-sm text-emerald-900">
                      {result.masked_email}
                    </p>
                    <p className="mt-1 font-normal text-emerald-800">
                      Linked to Roll Number <strong>{result.roll_number}</strong>.
                    </p>
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => {
                    onUseIdentifier(result.roll_number);
                    onClose();
                  }}
                  className="w-full rounded-xl bg-emerald-700 px-3 py-2 text-xs font-semibold text-white hover:bg-emerald-800 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-700 focus-visible:ring-offset-2"
                >
                  Use this Email to Sign In
                </button>
              </div>
            )}
          </div>

          <div className="flex justify-end gap-2 pt-1">
            <button
              type="button"
              onClick={onClose}
              className="rounded-xl border border-slate-300 bg-white px-3.5 py-2 text-xs font-semibold text-slate-800 hover:bg-slate-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-slate-900"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={loading}
              className="rounded-xl bg-slate-900 px-4 py-2 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-slate-900 focus-visible:ring-offset-2"
            >
              {loading ? "Searching..." : "Find My Email"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};

interface ResetPasswordModalProps {
  isOpen: boolean;
  initialIdentifier?: string;
  onClose: () => void;
  onResetSuccess: (identifier: string, message: string) => void;
}

export const ResetPasswordModal: React.FC<ResetPasswordModalProps> = ({
  isOpen,
  initialIdentifier = "",
  onClose,
  onResetSuccess,
}) => {
  const dialogRef = useRef<HTMLDivElement>(null);
  const [step, setStep] = useState<1 | 2>(1);
  const [identifier, setIdentifier] = useState(initialIdentifier);
  const [requestInfo, setRequestInfo] = useState<ForgotPasswordRequestResponse | null>(null);
  const [resetCode, setResetCode] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [showNewPassword, setShowNewPassword] = useState(false);
  const [showConfirmPassword, setShowConfirmPassword] = useState(false);
  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useModalAccessibility(isOpen, dialogRef, onClose);

  useEffect(() => {
    if (!isOpen) return;
    setStep(1);
    setIdentifier(initialIdentifier);
    setRequestInfo(null);
    setResetCode("");
    setNewPassword("");
    setConfirmPassword("");
    setShowNewPassword(false);
    setShowConfirmPassword(false);
    setErrorMsg(null);
  }, [isOpen, initialIdentifier]);

  if (!isOpen) return null;

  const handleRequestCode = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setErrorMsg(null);

    if (identifier.trim().length < 3) {
      setErrorMsg("Please enter your registered college email or roll number.");
      return;
    }

    setLoading(true);
    try {
      const res = await api.requestPasswordReset({
        identifier: identifier.trim(),
      });
      setRequestInfo(res);
      setStep(2);
    } catch (err) {
      setErrorMsg(
        err instanceof Error
          ? err.message
          : "Unable to send reset code right now."
      );
    } finally {
      setLoading(false);
    }
  };

  const handleConfirmReset = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setErrorMsg(null);

    if (!/^\d{6}$/.test(resetCode.trim())) {
      setErrorMsg("Please enter the 6-digit reset code.");
      return;
    }
    if (newPassword.length < 8) {
      setErrorMsg("New password must be at least 8 characters long.");
      return;
    }
    if (newPassword !== confirmPassword) {
      setErrorMsg("New password and confirm password do not match.");
      return;
    }

    setLoading(true);
    try {
      const res = await api.confirmPasswordReset({
        identifier: identifier.trim(),
        reset_code: resetCode.trim(),
        new_password: newPassword,
      });
      onResetSuccess(identifier.trim(), res.message);
      onClose();
    } catch (err) {
      setErrorMsg(
        err instanceof Error
          ? err.message
          : "Unable to reset password. Please check your reset code."
      );
    } finally {
      setLoading(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/70 p-4 backdrop-blur-sm"
      role="presentation"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby="reset-pw-modal-title"
        tabIndex={-1}
        className="w-full max-w-md overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-2xl focus:outline-none"
      >
        <div className="flex items-center justify-between border-b border-slate-200 px-5 py-3.5">
          <div className="flex items-center gap-2">
            <KeyRound className="h-4 w-4 text-slate-900" aria-hidden="true" />
            <h2 id="reset-pw-modal-title" className="text-sm font-semibold text-slate-900">
              Reset Password {step === 1 ? "(Step 1 of 2)" : "(Step 2 of 2)"}
            </h2>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close reset password dialog"
            className="inline-flex items-center gap-1 rounded-lg px-2 py-1 text-xs font-semibold text-slate-700 hover:bg-slate-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-slate-900"
          >
            <X className="h-4 w-4" aria-hidden="true" />
            <span>Close</span>
          </button>
        </div>

        {step === 1 ? (
          <form onSubmit={handleRequestCode} className="space-y-4 p-5" noValidate>
            <p className="text-xs text-slate-600">
              Enter your registered college email or roll number and we&apos;ll issue a 6-digit reset code valid for 15 minutes.
            </p>

            <div>
              <label
                htmlFor="reset-identifier"
                className="mb-1.5 block text-xs font-semibold text-slate-800"
              >
                Registered Email or Roll Number
              </label>
              <input
                id="reset-identifier"
                type="text"
                required
                value={identifier}
                onChange={(e) => setIdentifier(e.target.value)}
                placeholder="e.g., ananya@campus.edu or 2024CS1048"
                className="w-full rounded-xl border border-slate-300 bg-slate-50 px-3 py-2 text-sm text-slate-900 placeholder:text-slate-500 focus:border-slate-900 focus:bg-white focus:outline-none focus:ring-2 focus:ring-slate-900/20"
              />
            </div>

            {errorMsg && (
              <div
                role="alert"
                className="rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-xs font-medium text-rose-800"
              >
                {errorMsg}
              </div>
            )}

            <div className="flex justify-end gap-2 pt-1">
              <button
                type="button"
                onClick={onClose}
                className="rounded-xl border border-slate-300 bg-white px-3.5 py-2 text-xs font-semibold text-slate-800 hover:bg-slate-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-slate-900"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={loading}
                className="rounded-xl bg-slate-900 px-4 py-2 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-slate-900 focus-visible:ring-offset-2"
              >
                {loading ? "Sending..." : "Send Reset Code"}
              </button>
            </div>
          </form>
        ) : (
          <form onSubmit={handleConfirmReset} className="space-y-4 p-5" noValidate>
            <div
              aria-live="polite"
              className="space-y-1.5 rounded-xl border border-emerald-300 bg-emerald-50 p-3 text-xs text-emerald-950"
            >
              <p className="font-semibold">{requestInfo?.message}</p>
              {requestInfo?.dev_reset_code && (
                <p className="font-mono text-[11px] text-emerald-900">
                  Local Preview Code: <strong>{requestInfo.dev_reset_code}</strong>
                </p>
              )}
            </div>

            <div>
              <label
                htmlFor="reset-code-input"
                className="mb-1.5 block text-xs font-semibold text-slate-800"
              >
                6-Digit Reset Code
              </label>
              <input
                id="reset-code-input"
                type="text"
                inputMode="numeric"
                maxLength={6}
                required
                value={resetCode}
                onChange={(e) => setResetCode(e.target.value)}
                placeholder="Enter 6-digit code"
                className="w-full rounded-xl border border-slate-300 bg-slate-50 px-3 py-2 font-mono text-sm tracking-widest text-slate-900 placeholder:font-sans placeholder:tracking-normal placeholder:text-slate-500 focus:border-slate-900 focus:bg-white focus:outline-none focus:ring-2 focus:ring-slate-900/20"
              />
            </div>

            <div>
              <label
                htmlFor="reset-new-password"
                className="mb-1.5 block text-xs font-semibold text-slate-800"
              >
                New Password (minimum 8 characters)
              </label>
              <div className="relative">
                <input
                  id="reset-new-password"
                  type={showNewPassword ? "text" : "password"}
                  autoComplete="new-password"
                  minLength={8}
                  required
                  value={newPassword}
                  onChange={(e) => setNewPassword(e.target.value)}
                  placeholder="Enter new password"
                  className="w-full rounded-xl border border-slate-300 bg-slate-50 py-2 pl-3 pr-10 text-sm text-slate-900 placeholder:text-slate-500 focus:border-slate-900 focus:bg-white focus:outline-none focus:ring-2 focus:ring-slate-900/20"
                />
                <button
                  type="button"
                  onClick={() => setShowNewPassword((v) => !v)}
                  aria-label={showNewPassword ? "Hide new password" : "Show new password"}
                  className="absolute right-2.5 top-1/2 -translate-y-1/2 rounded-lg p-1 text-slate-600 hover:bg-slate-200 hover:text-slate-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-slate-900"
                >
                  {showNewPassword ? (
                    <EyeOff className="h-4 w-4" aria-hidden="true" />
                  ) : (
                    <Eye className="h-4 w-4" aria-hidden="true" />
                  )}
                </button>
              </div>
            </div>

            <div>
              <label
                htmlFor="reset-confirm-password"
                className="mb-1.5 block text-xs font-semibold text-slate-800"
              >
                Confirm New Password
              </label>
              <div className="relative">
                <input
                  id="reset-confirm-password"
                  type={showConfirmPassword ? "text" : "password"}
                  autoComplete="new-password"
                  minLength={8}
                  required
                  value={confirmPassword}
                  onChange={(e) => setConfirmPassword(e.target.value)}
                  placeholder="Re-enter new password"
                  className="w-full rounded-xl border border-slate-300 bg-slate-50 py-2 pl-3 pr-10 text-sm text-slate-900 placeholder:text-slate-500 focus:border-slate-900 focus:bg-white focus:outline-none focus:ring-2 focus:ring-slate-900/20"
                />
                <button
                  type="button"
                  onClick={() => setShowConfirmPassword((v) => !v)}
                  aria-label={
                    showConfirmPassword
                      ? "Hide confirm password"
                      : "Show confirm password"
                  }
                  className="absolute right-2.5 top-1/2 -translate-y-1/2 rounded-lg p-1 text-slate-600 hover:bg-slate-200 hover:text-slate-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-slate-900"
                >
                  {showConfirmPassword ? (
                    <EyeOff className="h-4 w-4" aria-hidden="true" />
                  ) : (
                    <Eye className="h-4 w-4" aria-hidden="true" />
                  )}
                </button>
              </div>
            </div>

            {errorMsg && (
              <div
                role="alert"
                className="rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-xs font-medium text-rose-800"
              >
                {errorMsg}
              </div>
            )}

            <div className="flex items-center justify-between gap-2 pt-1">
              <button
                type="button"
                onClick={() => {
                  setStep(1);
                  setErrorMsg(null);
                }}
                className="rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs font-semibold text-slate-800 hover:bg-slate-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-slate-900"
              >
                Back
              </button>
              <button
                type="submit"
                disabled={loading}
                className="rounded-xl bg-emerald-700 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-800 disabled:opacity-60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-700 focus-visible:ring-offset-2"
              >
                {loading ? "Updating..." : "Reset Password"}
              </button>
            </div>
          </form>
        )}
      </div>
    </div>
  );
};
