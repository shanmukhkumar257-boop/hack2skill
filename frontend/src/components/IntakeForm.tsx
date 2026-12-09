import React, { useRef, useState } from "react";
import { Camera, Trash2, Upload } from "lucide-react";
import type { CampusZone, ItemCreatePayload, ItemType, ReportType } from "../types";
import { compressImageFile } from "../utils/imageCompression";
import { CameraModal } from "./CameraModal";

const ZONES: CampusZone[] = [
  "Main Library",
  "Cafeteria",
  "Lecture Block A",
  "Sports Complex",
  "Admin Block",
];

function localDatetimeNow(): string {
  const d = new Date();
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(
    d.getHours()
  )}:${pad(d.getMinutes())}`;
}

interface IntakeFormProps {
  submitting: boolean;
  onSubmit: (payload: ItemCreatePayload) => Promise<void>;
}

export const IntakeForm: React.FC<IntakeFormProps> = ({ submitting, onSubmit }) => {
  const [reportType, setReportType] = useState<ReportType>("LOST");
  const [title, setTitle] = useState("");
  const [zone, setZone] = useState<CampusZone>("Main Library");
  const [timestamp, setTimestamp] = useState<string>(() => localDatetimeNow());
  const [description, setDescription] = useState("");
  const [photoDataUrl, setPhotoDataUrl] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const [cameraOpen, setCameraOpen] = useState(false);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const handleFileChange = async (event: React.ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    setFormError(null);
    try {
      const compressed = await compressImageFile(file);
      setPhotoDataUrl(compressed);
    } catch (err) {
      setFormError(err instanceof Error ? err.message : "Could not process image.");
    }
  };

  const handleFormSubmit = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setFormError(null);

    if (title.trim().length < 2) {
      setFormError("Please enter a descriptive item title (at least 2 characters).");
      return;
    }
    if (description.trim().length < 5) {
      setFormError("Please provide item details (at least 5 characters).");
      return;
    }

    try {
      const normalizedType: ItemType = reportType === "FOUND" ? "found" : "lost";
      await onSubmit({
        report_type: reportType,
        type: normalizedType,
        title: title.trim(),
        description: description.trim(),
        zone,
        timestamp,
        image_data_url: photoDataUrl,
      });
      setTitle("");
      setDescription("");
      setPhotoDataUrl(null);
    } catch (err) {
      setFormError(
        err instanceof Error
          ? err.message
          : "Unable to submit your report right now. Please try again."
      );
    }
  };

  return (
    <section
      aria-labelledby="intake-section-heading"
      className="rounded-2xl border border-slate-200 bg-white shadow-sm"
    >
      <h2 id="intake-section-heading" className="sr-only">
        Report Lost or Found Item
      </h2>

      <div
        role="tablist"
        aria-label="Report type"
        className="grid grid-cols-2 border-b border-slate-200 p-1.5"
      >
        <button
          id="tab-lost"
          type="button"
          role="tab"
          aria-selected={reportType === "LOST"}
          onClick={() => setReportType("LOST")}
          className={`rounded-xl py-2.5 text-sm font-semibold transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-slate-900 ${
            reportType === "LOST"
              ? "bg-slate-900 text-white shadow-sm"
              : "text-slate-700 hover:bg-slate-50 hover:text-slate-900"
          }`}
        >
          Report Lost Item
        </button>
        <button
          id="tab-found"
          type="button"
          role="tab"
          aria-selected={reportType === "FOUND"}
          onClick={() => setReportType("FOUND")}
          className={`rounded-xl py-2.5 text-sm font-semibold transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-800 ${
            reportType === "FOUND"
              ? "bg-emerald-700 text-white shadow-sm"
              : "text-slate-700 hover:bg-slate-50 hover:text-slate-900"
          }`}
        >
          Submit Found Item
        </button>
      </div>

      <form onSubmit={handleFormSubmit} className="space-y-4 p-5" noValidate>
        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <label
              htmlFor="item-title"
              className="mb-1.5 block text-xs font-semibold text-slate-800"
            >
              Item Title
            </label>
            <input
              id="item-title"
              type="text"
              required
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="e.g., Black Laptop Backpack with Keychain"
              className="w-full rounded-xl border border-slate-300 bg-slate-50 px-3 py-2 text-sm text-slate-900 placeholder:text-slate-500 focus:border-slate-900 focus:bg-white focus:outline-none focus:ring-2 focus:ring-slate-900/20"
            />
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label
                htmlFor="item-zone"
                className="mb-1.5 block text-xs font-semibold text-slate-800"
              >
                Campus Zone
              </label>
              <select
                id="item-zone"
                value={zone}
                onChange={(e) => setZone(e.target.value as CampusZone)}
                className="w-full rounded-xl border border-slate-300 bg-slate-50 px-2.5 py-2 text-sm text-slate-900 focus:border-slate-900 focus:bg-white focus:outline-none focus:ring-2 focus:ring-slate-900/20"
              >
                {ZONES.map((z) => (
                  <option key={z} value={z}>
                    {z}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label
                htmlFor="item-time"
                className="mb-1.5 block text-xs font-semibold text-slate-800"
              >
                Date &amp; Time
              </label>
              <input
                id="item-time"
                type="datetime-local"
                required
                value={timestamp}
                onChange={(e) => setTimestamp(e.target.value)}
                className="w-full rounded-xl border border-slate-300 bg-slate-50 px-2.5 py-2 text-xs text-slate-900 focus:border-slate-900 focus:bg-white focus:outline-none focus:ring-2 focus:ring-slate-900/20"
              />
            </div>
          </div>
        </div>

        <div>
          <label
            htmlFor="item-desc"
            className="mb-1.5 block text-xs font-semibold text-slate-800"
          >
            Description &amp; Distinctive Details
          </label>
          <textarea
            id="item-desc"
            rows={3}
            required
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            placeholder="Describe color, brand, scratches, stickers, or what's inside. Personal ID or phone numbers are automatically hidden for your privacy."
            className="w-full rounded-xl border border-slate-300 bg-slate-50 px-3 py-2 text-sm text-slate-900 placeholder:text-slate-500 focus:border-slate-900 focus:bg-white focus:outline-none focus:ring-2 focus:ring-slate-900/20"
          />
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-dashed border-slate-300 bg-slate-50/70 p-3">
          <div className="flex items-center gap-3">
            <div className="flex h-14 w-16 shrink-0 items-center justify-center overflow-hidden rounded-lg border border-slate-300 bg-white text-slate-600">
              {photoDataUrl ? (
                <img
                  src={photoDataUrl}
                  alt="Selected item preview"
                  className="h-full w-full object-cover"
                />
              ) : (
                <Upload className="h-5 w-5" aria-hidden="true" />
              )}
            </div>
            <div>
              <p className="text-xs font-semibold text-slate-900">
                Item Photo (Optional)
              </p>
              <p className="text-[11px] text-slate-600">
                Upload a clear photo to help match your item faster. Photos of found items stay blurred until ownership is verified.
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <label htmlFor="item-photo-upload" className="sr-only">
              Upload item photo (JPEG, PNG, or WebP, max 5MB)
            </label>
            <input
              id="item-photo-upload"
              ref={fileInputRef}
              type="file"
              accept="image/png,image/jpeg,image/webp"
              onChange={handleFileChange}
              className="hidden"
            />
            <button
              type="button"
              onClick={() => fileInputRef.current?.click()}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-800 hover:bg-slate-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-slate-900"
            >
              <Upload className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Upload</span>
            </button>
            <button
              type="button"
              onClick={() => setCameraOpen(true)}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-800 hover:bg-slate-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-slate-900"
            >
              <Camera className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Camera</span>
            </button>
            {photoDataUrl && (
              <button
                type="button"
                onClick={() => setPhotoDataUrl(null)}
                aria-label="Clear uploaded photo"
                className="inline-flex items-center gap-1 rounded-lg border border-rose-300 bg-rose-50 px-2.5 py-1.5 text-xs font-semibold text-rose-800 hover:bg-rose-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-rose-700"
              >
                <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Clear</span>
              </button>
            )}
          </div>
        </div>

        {formError && (
          <div
            role="alert"
            className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs font-medium text-rose-800"
          >
            {formError}
          </div>
        )}

        <div className="flex justify-end pt-1">
          <button
            type="submit"
            disabled={submitting}
            className={`inline-flex items-center gap-2 rounded-xl px-5 py-2.5 text-sm font-semibold text-white shadow-sm transition disabled:opacity-60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-offset-2 ${
              reportType === "LOST"
                ? "bg-slate-900 hover:bg-slate-800 focus-visible:ring-slate-900"
                : "bg-emerald-700 hover:bg-emerald-800 focus-visible:ring-emerald-700"
            }`}
          >
            {submitting
              ? "Submitting..."
              : reportType === "LOST"
              ? "Submit Lost Report"
              : "Submit Found Item"}
          </button>
        </div>
      </form>

      <CameraModal
        isOpen={cameraOpen}
        onClose={() => setCameraOpen(false)}
        onCapture={(url) => setPhotoDataUrl(url)}
      />
    </section>
  );
};
