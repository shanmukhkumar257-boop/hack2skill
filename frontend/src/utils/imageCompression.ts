const ALLOWED_MIMES = new Set(["image/jpeg", "image/png", "image/webp"]);
const MAX_UPLOAD_BYTES = 5 * 1024 * 1024;
const TARGET_MAX_WIDTH = 1024;
const JPEG_QUALITY = 0.8;

/**
 * Resize and compress an image File or HTMLVideoElement frame to JPEG (<=1024px wide, 0.8 quality)
 * before uploading to minimize bandwidth and Gemini Vision token latency.
 */
export async function compressImageFile(file: File): Promise<string> {
  if (!ALLOWED_MIMES.has(file.type)) {
    throw new Error("Unsupported file type. Please select a JPEG, PNG, or WebP image.");
  }
  if (file.size > MAX_UPLOAD_BYTES) {
    throw new Error("Image exceeds the 5MB maximum upload limit.");
  }

  const objectUrl = URL.createObjectURL(file);
  try {
    const img = await loadImage(objectUrl);
    return renderCompressedJpeg(img, img.naturalWidth || img.width, img.naturalHeight || img.height);
  } finally {
    URL.revokeObjectURL(objectUrl);
  }
}

export function compressVideoFrame(video: HTMLVideoElement): string {
  const width = video.videoWidth || 640;
  const height = video.videoHeight || 480;
  return renderCompressedJpeg(video, width, height);
}

function loadImage(src: string): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.onload = () => resolve(img);
    img.onerror = () => reject(new Error("Failed to decode selected image."));
    img.src = src;
  });
}

function renderCompressedJpeg(
  source: CanvasImageSource,
  naturalWidth: number,
  naturalHeight: number
): string {
  const scale = naturalWidth > TARGET_MAX_WIDTH ? TARGET_MAX_WIDTH / naturalWidth : 1;
  const targetWidth = Math.max(1, Math.round(naturalWidth * scale));
  const targetHeight = Math.max(1, Math.round(naturalHeight * scale));

  const canvas = document.createElement("canvas");
  canvas.width = targetWidth;
  canvas.height = targetHeight;
  const ctx = canvas.getContext("2d");
  if (!ctx) {
    throw new Error("Canvas 2D context unavailable for image compression.");
  }
  ctx.drawImage(source, 0, 0, targetWidth, targetHeight);
  return canvas.toDataURL("image/jpeg", JPEG_QUALITY);
}
