import React, { useEffect, useRef, useState } from "react";
import { AlertTriangle, Lock, Mail, MessageSquare, Send, ShieldCheck, X } from "lucide-react";
import { ApiError, api } from "../services/api";
import type {
  ChatMessage,
  PublicItem,
  SimulatedNotification,
  VerifyOutcome,
} from "../types";
import { useModalAccessibility } from "../utils/focusTrap";

interface VerificationModalProps {
  item: PublicItem | null;
  onClose: () => void;
  onVerified: (itemId: string, unblurredImageUrl: string | null) => Promise<void>;
}

export const VerificationModal: React.FC<VerificationModalProps> = ({
  item,
  onClose,
  onVerified,
}) => {
  const dialogRef = useRef<HTMLDivElement>(null);
  const chatEndRef = useRef<HTMLDivElement>(null);

  const [sessionId, setSessionId] = useState<string | undefined>(undefined);
  const [history, setHistory] = useState<ChatMessage[]>([]);
  const [outcome, setOutcome] = useState<VerifyOutcome>("ASKING");
  const [failedAttempts, setFailedAttempts] = useState(0);
  const [maxAttempts, setMaxAttempts] = useState(2);
  const [isLocked, setIsLocked] = useState(false);
  const [loading, setLoading] = useState(false);
  const [answer, setAnswer] = useState("");
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const [recoveryPin, setRecoveryPin] = useState<string | null>(null);
  const [recoveryQr, setRecoveryQr] = useState<string | null>(null);
  const [pickupLocation, setPickupLocation] = useState<string | null>(null);
  const [unblurredImage, setUnblurredImage] = useState<string | null>(null);
  const [notifications, setNotifications] = useState<SimulatedNotification[]>([]);

  const isOpen = item !== null;
  useModalAccessibility(isOpen, dialogRef, onClose);

  useEffect(() => {
    if (!item) return;

    let active = true;
    setSessionId(undefined);
    setHistory([]);
    setOutcome(
      item.status === "verified" || item.status === "recovered" ? "VERIFIED" : "ASKING"
    );
    setFailedAttempts(0);
    setMaxAttempts(2);
    setIsLocked(false);
    setErrorMsg(null);
    setAnswer("");
    setRecoveryPin(null);
    setRecoveryQr(null);
    setPickupLocation(null);
    setUnblurredImage(null);
    setNotifications([]);
    setLoading(true);

    api
      .startVerification(item.id)
      .then((res) => {
        if (!active) return;
        setSessionId(res.session_id);
        setHistory(res.history);
        setOutcome(res.outcome);
        setFailedAttempts(res.failed_attempts);
        setMaxAttempts(res.max_attempts);
        setIsLocked(res.is_locked);
      })
      .catch((err) => {
        if (!active) return;
        setErrorMsg(
          err instanceof Error
            ? err.message
            : "Unable to start verification right now. Please try again."
        );
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, [item]);

  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [history, loading]);

  if (!item) return null;

  const isFound = item.report_type === "FOUND" || item.type === "found";
  const unlocked =
    !isFound ||
    outcome === "VERIFIED" ||
    item.status === "verified" ||
    item.status === "recovered";
  const displayedPhoto = unblurredImage ?? item.image_data_url;

  const handleSubmit = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (loading || isLocked || outcome !== "ASKING" || !answer.trim()) return;

    const trimmed = answer.trim();
    setAnswer("");
    setErrorMsg(null);
    setHistory((prev) => [...prev, { sender: "user", text: trimmed }]);
    setLoading(true);

    try {
      const res = await api.submitVerification(item.id, trimmed, sessionId);
      setSessionId(res.session_id);
      setHistory(res.history);
      setOutcome(res.outcome);
      setFailedAttempts(res.failed_attempts);
      setMaxAttempts(res.max_attempts);
      setIsLocked(res.is_locked);

      if (res.outcome === "VERIFIED") {
        setRecoveryPin(res.recovery_pin);
        setRecoveryQr(res.recovery_qr_data_url);
        setPickupLocation(res.pickup_location);
        setUnblurredImage(res.unblurred_image_data_url);
        setNotifications(res.notifications);
        await onVerified(item.id, res.unblurred_image_data_url);
      }
    } catch (err) {
      if (err instanceof ApiError && (err.status === 429 || err.status === 403)) {
        setIsLocked(true);
        setOutcome("LOCKED");
      }
      setErrorMsg(
        err instanceof Error
          ? err.message
          : "Unable to check your answer right now. Please try again."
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
        aria-labelledby="verify-modal-title"
        tabIndex={-1}
        className="flex max-h-[90vh] w-full max-w-3xl flex-col overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-2xl focus:outline-none"
      >
        <div className="flex items-center justify-between border-b border-slate-200 px-5 py-3.5">
          <div>
            <h2 id="verify-modal-title" className="text-sm font-semibold text-slate-900">
              Verify Item Ownership
            </h2>
            <p className="text-xs text-slate-600">{item.title}</p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close verification dialog"
            className="inline-flex items-center gap-1 rounded-lg px-2.5 py-1 text-xs font-semibold text-slate-700 hover:bg-slate-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-slate-900"
          >
            <X className="h-4 w-4" aria-hidden="true" />
            <span>Close</span>
          </button>
        </div>

        <div className="grid flex-1 overflow-hidden md:grid-cols-5">
          {/* Left Panel: Photo + Public Summary + Recovery Pass */}
          <div className="flex flex-col justify-between overflow-y-auto border-b border-slate-200 bg-slate-50 p-4 md:col-span-2 md:border-b-0 md:border-r">
            <div className="space-y-3">
              {displayedPhoto && (
                <div className="relative h-44 overflow-hidden rounded-xl border border-slate-300 bg-slate-200">
                  <img
                    src={displayedPhoto}
                    alt={
                      unlocked
                        ? `Unblurred photo of ${item.title}`
                        : `Blurred photo of ${item.title} locked until verified`
                    }
                    className={`${
                      unlocked ? "unblurred-photo" : "blurred-photo"
                    } h-full w-full object-cover transition duration-700`}
                  />
                  <div
                    className={`absolute left-2.5 top-2.5 inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-[11px] font-semibold ${
                      unlocked
                        ? "bg-emerald-800 text-white"
                        : "bg-slate-950/90 text-amber-200"
                    }`}
                  >
                    {unlocked ? (
                      <>
                        <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
                        <span>Photo Unlocked</span>
                      </>
                    ) : (
                      <>
                        <Lock className="h-3.5 w-3.5" aria-hidden="true" />
                        <span>Locked Until Verified</span>
                      </>
                    )}
                  </div>
                </div>
              )}

              <div className="rounded-xl border border-slate-200 bg-white p-3 text-xs text-slate-700">
                <p className="font-semibold text-slate-900">Item Summary</p>
                <p className="mt-1 leading-relaxed">
                  {item.extraction.redacted_public_summary}
                </p>
              </div>
            </div>

            {recoveryPin && recoveryQr ? (
              <div className="mt-4 space-y-3 rounded-xl border border-emerald-300 bg-emerald-50 p-3.5 text-center">
                <p className="text-xs font-bold text-emerald-900">
                  Recovery Pass Issued
                </p>
                <div className="flex justify-center">
                  <img
                    src={recoveryQr}
                    alt={`Recovery QR code for PIN ${recoveryPin}`}
                    className="h-24 w-24 rounded-lg bg-white p-1.5 shadow-sm"
                  />
                </div>
                <div>
                  <p className="text-[11px] font-medium text-emerald-800">
                    6-Digit Pickup PIN
                  </p>
                  <p className="font-mono text-xl font-bold tracking-widest text-emerald-950">
                    {recoveryPin}
                  </p>
                  {pickupLocation && (
                    <p className="mt-1 text-[11px] font-medium text-emerald-800">
                      Pickup: {pickupLocation}
                    </p>
                  )}
                </div>

                {notifications.length > 0 && (
                  <div className="space-y-1.5 border-t border-emerald-200 pt-2 text-left">
                    {notifications.map((n) => (
                      <div
                        key={n.channel}
                        className="flex items-start gap-1.5 rounded-lg bg-white px-2 py-1.5 text-[11px] text-slate-800"
                      >
                        {n.channel === "Email" ? (
                          <Mail className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-800" aria-hidden="true" />
                        ) : (
                          <MessageSquare className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-800" aria-hidden="true" />
                        )}
                        <span>
                          <strong>{n.channel}:</strong> {n.message}
                        </span>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            ) : (
              <div className="mt-4 space-y-2 rounded-xl border border-slate-200 bg-white p-3 text-[11px] text-slate-700">
                <p>
                  Answer a couple of questions about details only the owner would know to unlock the photo and receive your 6-digit pickup PIN.
                </p>
                <p className="font-semibold text-slate-900">
                  Attempts used: {failedAttempts} of {maxAttempts}
                </p>
              </div>
            )}
          </div>

          {/* Right Panel: Live Verification Chat */}
          <div className="flex flex-col overflow-hidden md:col-span-3">
            <div
              aria-live="polite"
              aria-label="Verification chat transcript"
              className="flex-1 space-y-3 overflow-y-auto p-4"
            >
              {history.map((msg, idx) => (
                <div
                  key={`${msg.sender}-${idx}`}
                  className={`flex ${
                    msg.sender === "user" ? "justify-end" : "justify-start"
                  }`}
                >
                  <div
                    className={`max-w-[85%] rounded-2xl px-3.5 py-2.5 text-xs leading-relaxed ${
                      msg.sender === "user"
                        ? "bg-slate-900 text-white"
                        : "border border-slate-200 bg-slate-50 text-slate-900"
                    }`}
                  >
                    {msg.text}
                  </div>
                </div>
              ))}

              {loading && (
                <div className="text-xs font-medium text-slate-600">
                  Checking your answers...
                </div>
              )}

              {isLocked && (
                <div
                  role="alert"
                  className="flex items-start gap-2 rounded-xl border border-rose-300 bg-rose-50 p-3 text-xs font-medium text-rose-900"
                >
                  <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
                  <span>
                    Verification locked after 2 failed attempts. Visit the campus Security Desk with your student or staff ID.
                  </span>
                </div>
              )}

              {errorMsg && !isLocked && (
                <div
                  role="alert"
                  className="rounded-xl border border-rose-300 bg-rose-50 p-3 text-xs font-medium text-rose-900"
                >
                  {errorMsg}
                </div>
              )}
              <div ref={chatEndRef} />
            </div>

            <form
              onSubmit={handleSubmit}
              className="flex items-center gap-2 border-t border-slate-200 bg-white p-3"
            >
              <label htmlFor="verify-answer-input" className="sr-only">
                Describe hidden ownership details
              </label>
              <input
                id="verify-answer-input"
                type="text"
                disabled={loading || isLocked || outcome !== "ASKING"}
                value={answer}
                onChange={(e) => setAnswer(e.target.value)}
                placeholder={
                  isLocked
                    ? "Verification locked"
                    : outcome === "VERIFIED"
                    ? "Ownership verified!"
                    : "Describe the hidden details..."
                }
                className="flex-1 rounded-xl border border-slate-300 bg-slate-50 px-3 py-2 text-xs text-slate-900 placeholder:text-slate-500 focus:border-slate-900 focus:bg-white focus:outline-none focus:ring-2 focus:ring-slate-900/20 disabled:opacity-60"
              />
              <button
                type="submit"
                disabled={loading || isLocked || outcome !== "ASKING" || !answer.trim()}
                aria-label="Send verification answer"
                className="inline-flex items-center gap-1.5 rounded-xl bg-slate-900 px-3.5 py-2 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-slate-900 focus-visible:ring-offset-2"
              >
                <Send className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Reply</span>
              </button>
            </form>
          </div>
        </div>
      </div>
    </div>
  );
};
