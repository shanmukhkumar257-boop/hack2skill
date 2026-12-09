import React, { useState } from "react";
import { Eye, EyeOff, Lock, Search, ShieldCheck, UserPlus } from "lucide-react";
import { api, setStoredAuthSession } from "../services/api";
import type { StudentProfile, StudentYear } from "../types";
import { FindEmailModal, ResetPasswordModal } from "./AuthRecoveryModals";

type AuthMode = "login" | "register";

const STUDENT_YEARS: StudentYear[] = [
  "1st Year",
  "2nd Year",
  "3rd Year",
  "4th Year",
];

interface AuthPageProps {
  onAuthenticated: (student: StudentProfile) => void;
}

export const AuthPage: React.FC<AuthPageProps> = ({ onAuthenticated }) => {
  const [mode, setMode] = useState<AuthMode>("login");
  const [submitting, setSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [successBanner, setSuccessBanner] = useState<string | null>(null);
  const [findEmailOpen, setFindEmailOpen] = useState(false);
  const [resetPasswordOpen, setResetPasswordOpen] = useState(false);

  // Login state
  const [identifier, setIdentifier] = useState("");
  const [loginPassword, setLoginPassword] = useState("");
  const [showLoginPassword, setShowLoginPassword] = useState(false);

  // Registration state
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [rollNumber, setRollNumber] = useState("");
  const [studentClass, setStudentClass] = useState("");
  const [year, setYear] = useState<StudentYear>("1st Year");
  const [registerPassword, setRegisterPassword] = useState("");
  const [showRegisterPassword, setShowRegisterPassword] = useState(false);

  const switchMode = (nextMode: AuthMode) => {
    setMode(nextMode);
    setErrorMsg(null);
    setSuccessBanner(null);
  };

  const handleLoginSubmit = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setErrorMsg(null);

    if (!identifier.trim() || !loginPassword) {
      setErrorMsg("Please enter your college email or roll number and password.");
      return;
    }

    setSubmitting(true);
    try {
      const auth = await api.login({
        identifier: identifier.trim(),
        password: loginPassword,
      });
      const stored = setStoredAuthSession(auth);
      onAuthenticated(stored.student);
    } catch (err) {
      setErrorMsg(
        err instanceof Error
          ? err.message
          : "Unable to sign in right now. Please check your details."
      );
    } finally {
      setSubmitting(false);
    }
  };

  const handleRegisterSubmit = async (
    event: React.FormEvent<HTMLFormElement>
  ) => {
    event.preventDefault();
    setErrorMsg(null);

    if (fullName.trim().length < 2) {
      setErrorMsg("Please enter your full name.");
      return;
    }
    if (!email.includes("@")) {
      setErrorMsg("Please enter a valid college email address.");
      return;
    }
    if (rollNumber.trim().length < 3) {
      setErrorMsg("Please enter your registration or roll number.");
      return;
    }
    if (!studentClass.trim()) {
      setErrorMsg("Please enter your class or section (e.g., CSE-A).");
      return;
    }
    if (registerPassword.length < 8) {
      setErrorMsg("Password must be at least 8 characters long.");
      return;
    }

    setSubmitting(true);
    try {
      const auth = await api.register({
        full_name: fullName.trim(),
        email: email.trim(),
        roll_number: rollNumber.trim(),
        student_class: studentClass.trim(),
        year,
        password: registerPassword,
      });
      const stored = setStoredAuthSession(auth);
      onAuthenticated(stored.student);
    } catch (err) {
      setErrorMsg(
        err instanceof Error
          ? err.message
          : "Unable to complete registration. Please try again."
      );
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="flex min-h-screen flex-col justify-center bg-slate-50 px-4 py-10 text-slate-900">
      <div className="mx-auto w-full max-w-md space-y-6">
        {/* Brand Header */}
        <div className="text-center">
          <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-slate-900 text-emerald-300 shadow-sm">
            <Search className="h-6 w-6" aria-hidden="true" />
          </div>
          <h1 className="mt-3 text-2xl font-bold tracking-tight text-slate-900">
            FindBack Student Portal
          </h1>
          <p className="mt-1 text-xs text-slate-600">
            Smart Campus Lost &amp; Found &amp; Item Recovery
          </p>
        </div>

        {/* Auth Card */}
        <section
          aria-label="Student authentication"
          className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm"
        >
          <div
            role="tablist"
            aria-label="Choose sign in or registration"
            className="grid grid-cols-2 border-b border-slate-200 p-1.5"
          >
            <button
              type="button"
              role="tab"
              aria-selected={mode === "login"}
              onClick={() => switchMode("login")}
              className={`rounded-xl py-2.5 text-sm font-semibold transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-slate-900 ${
                mode === "login"
                  ? "bg-slate-900 text-white shadow-sm"
                  : "text-slate-700 hover:bg-slate-50 hover:text-slate-900"
              }`}
            >
              Student Login
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={mode === "register"}
              onClick={() => switchMode("register")}
              className={`rounded-xl py-2.5 text-sm font-semibold transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-800 ${
                mode === "register"
                  ? "bg-emerald-700 text-white shadow-sm"
                  : "text-slate-700 hover:bg-slate-50 hover:text-slate-900"
              }`}
            >
              Student Registration
            </button>
          </div>

          {mode === "login" ? (
            <form onSubmit={handleLoginSubmit} className="space-y-4 p-6" noValidate>
              <div>
                <label
                  htmlFor="login-identifier"
                  className="mb-1.5 block text-xs font-semibold text-slate-800"
                >
                  College Email or Registration / Roll Number
                </label>
                <input
                  id="login-identifier"
                  type="text"
                  autoComplete="username"
                  required
                  value={identifier}
                  onChange={(e) => setIdentifier(e.target.value)}
                  placeholder="e.g., ananya@campus.edu or 2024CS1048"
                  className="w-full rounded-xl border border-slate-300 bg-slate-50 px-3 py-2.5 text-sm text-slate-900 placeholder:text-slate-500 focus:border-slate-900 focus:bg-white focus:outline-none focus:ring-2 focus:ring-slate-900/20"
                />
              </div>

              <div>
                <label
                  htmlFor="login-password"
                  className="mb-1.5 block text-xs font-semibold text-slate-800"
                >
                  Password
                </label>
                <div className="relative">
                  <input
                    id="login-password"
                    type={showLoginPassword ? "text" : "password"}
                    autoComplete="current-password"
                    required
                    value={loginPassword}
                    onChange={(e) => setLoginPassword(e.target.value)}
                    placeholder="Enter your password"
                    className="w-full rounded-xl border border-slate-300 bg-slate-50 py-2.5 pl-3 pr-10 text-sm text-slate-900 placeholder:text-slate-500 focus:border-slate-900 focus:bg-white focus:outline-none focus:ring-2 focus:ring-slate-900/20"
                  />
                  <button
                    type="button"
                    onClick={() => setShowLoginPassword((v) => !v)}
                    aria-label={showLoginPassword ? "Hide password" : "Show password"}
                    className="absolute right-2.5 top-1/2 -translate-y-1/2 rounded-lg p-1 text-slate-600 hover:bg-slate-200 hover:text-slate-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-slate-900"
                  >
                    {showLoginPassword ? (
                      <EyeOff className="h-4 w-4" aria-hidden="true" />
                    ) : (
                      <Eye className="h-4 w-4" aria-hidden="true" />
                    )}
                  </button>
                </div>

                <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-xs">
                  <button
                    type="button"
                    onClick={() => {
                      setErrorMsg(null);
                      setFindEmailOpen(true);
                    }}
                    className="rounded font-medium text-emerald-800 hover:text-emerald-950 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-700"
                  >
                    Forgot Registered Email?
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setErrorMsg(null);
                      setResetPasswordOpen(true);
                    }}
                    className="rounded font-medium text-slate-700 hover:text-slate-950 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-slate-900"
                  >
                    Forgot Password?
                  </button>
                </div>
              </div>

              <div aria-live="polite">
                {successBanner && (
                  <div className="rounded-xl border border-emerald-300 bg-emerald-50 px-3 py-2 text-xs font-medium text-emerald-900">
                    {successBanner}
                  </div>
                )}
              </div>

              {errorMsg && (
                <div
                  role="alert"
                  className="rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-xs font-medium text-rose-800"
                >
                  {errorMsg}
                </div>
              )}

              <button
                type="submit"
                disabled={submitting}
                className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-slate-900 px-4 py-2.5 text-sm font-semibold text-white shadow-sm transition hover:bg-slate-800 disabled:opacity-60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-slate-900 focus-visible:ring-offset-2"
              >
                <Lock className="h-4 w-4" aria-hidden="true" />
                <span>{submitting ? "Signing In..." : "Sign In to Portal"}</span>
              </button>
            </form>
          ) : (
            <form onSubmit={handleRegisterSubmit} className="space-y-3.5 p-6" noValidate>
              <div>
                <label
                  htmlFor="reg-full-name"
                  className="mb-1 block text-xs font-semibold text-slate-800"
                >
                  Full Name
                </label>
                <input
                  id="reg-full-name"
                  type="text"
                  autoComplete="name"
                  required
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  placeholder="e.g., Ananya Kulkarni"
                  className="w-full rounded-xl border border-slate-300 bg-slate-50 px-3 py-2 text-sm text-slate-900 placeholder:text-slate-500 focus:border-slate-900 focus:bg-white focus:outline-none focus:ring-2 focus:ring-slate-900/20"
                />
              </div>

              <div>
                <label
                  htmlFor="reg-email"
                  className="mb-1 block text-xs font-semibold text-slate-800"
                >
                  College Email
                </label>
                <input
                  id="reg-email"
                  type="email"
                  autoComplete="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="e.g., ananya@campus.edu"
                  className="w-full rounded-xl border border-slate-300 bg-slate-50 px-3 py-2 text-sm text-slate-900 placeholder:text-slate-500 focus:border-slate-900 focus:bg-white focus:outline-none focus:ring-2 focus:ring-slate-900/20"
                />
              </div>

              <div>
                <label
                  htmlFor="reg-roll"
                  className="mb-1 block text-xs font-semibold text-slate-800"
                >
                  Registration / Roll Number
                </label>
                <input
                  id="reg-roll"
                  type="text"
                  required
                  value={rollNumber}
                  onChange={(e) => setRollNumber(e.target.value)}
                  placeholder="e.g., 2024CS1048"
                  className="w-full rounded-xl border border-slate-300 bg-slate-50 px-3 py-2 text-sm uppercase text-slate-900 placeholder:normal-case placeholder:text-slate-500 focus:border-slate-900 focus:bg-white focus:outline-none focus:ring-2 focus:ring-slate-900/20"
                />
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label
                    htmlFor="reg-class"
                    className="mb-1 block text-xs font-semibold text-slate-800"
                  >
                    Class / Section
                  </label>
                  <input
                    id="reg-class"
                    type="text"
                    required
                    value={studentClass}
                    onChange={(e) => setStudentClass(e.target.value)}
                    placeholder="e.g., CSE-A"
                    className="w-full rounded-xl border border-slate-300 bg-slate-50 px-3 py-2 text-sm text-slate-900 placeholder:text-slate-500 focus:border-slate-900 focus:bg-white focus:outline-none focus:ring-2 focus:ring-slate-900/20"
                  />
                </div>
                <div>
                  <label
                    htmlFor="reg-year"
                    className="mb-1 block text-xs font-semibold text-slate-800"
                  >
                    Year
                  </label>
                  <select
                    id="reg-year"
                    value={year}
                    onChange={(e) => setYear(e.target.value as StudentYear)}
                    className="w-full rounded-xl border border-slate-300 bg-slate-50 px-2.5 py-2 text-sm text-slate-900 focus:border-slate-900 focus:bg-white focus:outline-none focus:ring-2 focus:ring-slate-900/20"
                  >
                    {STUDENT_YEARS.map((y) => (
                      <option key={y} value={y}>
                        {y}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              <div>
                <label
                  htmlFor="reg-password"
                  className="mb-1 block text-xs font-semibold text-slate-800"
                >
                  Password (minimum 8 characters)
                </label>
                <div className="relative">
                  <input
                    id="reg-password"
                    type={showRegisterPassword ? "text" : "password"}
                    autoComplete="new-password"
                    minLength={8}
                    required
                    value={registerPassword}
                    onChange={(e) => setRegisterPassword(e.target.value)}
                    placeholder="Create a strong password"
                    className="w-full rounded-xl border border-slate-300 bg-slate-50 py-2 pl-3 pr-10 text-sm text-slate-900 placeholder:text-slate-500 focus:border-slate-900 focus:bg-white focus:outline-none focus:ring-2 focus:ring-slate-900/20"
                  />
                  <button
                    type="button"
                    onClick={() => setShowRegisterPassword((v) => !v)}
                    aria-label={showRegisterPassword ? "Hide password" : "Show password"}
                    className="absolute right-2.5 top-1/2 -translate-y-1/2 rounded-lg p-1 text-slate-600 hover:bg-slate-200 hover:text-slate-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-slate-900"
                  >
                    {showRegisterPassword ? (
                      <EyeOff className="h-4 w-4" aria-hidden="true" />
                    ) : (
                      <Eye className="h-4 w-4" aria-hidden="true" />
                    )}
                  </button>
                </div>

                <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-xs">
                  <button
                    type="button"
                    onClick={() => {
                      setErrorMsg(null);
                      setFindEmailOpen(true);
                    }}
                    className="rounded font-medium text-emerald-800 hover:text-emerald-950 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-700"
                  >
                    Forgot Registered Email?
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setErrorMsg(null);
                      setResetPasswordOpen(true);
                    }}
                    className="rounded font-medium text-slate-700 hover:text-slate-950 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-slate-900"
                  >
                    Forgot Password?
                  </button>
                </div>
              </div>

              <div aria-live="polite">
                {successBanner && (
                  <div className="rounded-xl border border-emerald-300 bg-emerald-50 px-3 py-2 text-xs font-medium text-emerald-900">
                    {successBanner}
                  </div>
                )}
              </div>

              {errorMsg && (
                <div
                  role="alert"
                  className="rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-xs font-medium text-rose-800"
                >
                  {errorMsg}
                </div>
              )}

              <button
                type="submit"
                disabled={submitting}
                className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-emerald-700 px-4 py-2.5 text-sm font-semibold text-white shadow-sm transition hover:bg-emerald-800 disabled:opacity-60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-700 focus-visible:ring-offset-2"
              >
                <UserPlus className="h-4 w-4" aria-hidden="true" />
                <span>
                  {submitting ? "Creating Account..." : "Create Student Account"}
                </span>
              </button>
            </form>
          )}
        </section>

        <div className="flex items-center justify-center gap-2 text-xs text-slate-600">
          <ShieldCheck className="h-4 w-4 text-emerald-700" aria-hidden="true" />
          <span>
            Restricted to verified students. Your roll number and email stay private on public feeds.
          </span>
        </div>
      </div>

      <FindEmailModal
        isOpen={findEmailOpen}
        onClose={() => setFindEmailOpen(false)}
        onUseIdentifier={(foundIdentifier) => {
          setIdentifier(foundIdentifier);
          setMode("login");
          setErrorMsg(null);
          setSuccessBanner(
            `Account ${foundIdentifier} selected. Enter your password to sign in.`
          );
        }}
      />

      <ResetPasswordModal
        isOpen={resetPasswordOpen}
        initialIdentifier={identifier}
        onClose={() => setResetPasswordOpen(false)}
        onResetSuccess={(updatedIdentifier, message) => {
          setIdentifier(updatedIdentifier);
          setLoginPassword("");
          setMode("login");
          setErrorMsg(null);
          setSuccessBanner(message);
        }}
      />
    </div>
  );
};
