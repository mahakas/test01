"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { Eraser, Grid3X3, PenTool, Send, Trash2, Undo2 } from "lucide-react";

type ToolKind = "pen" | "highlighter" | "eraser";
type BgKind = "grid" | "plain" | "lined";

type Point = { x: number; y: number };
type Stroke = {
  tool: ToolKind;
  color: string;
  size: number;
  points: Point[];
};

export type InteractiveWhiteboardProps = {
  bookId: number;
  gradeNumber: number;
  majorCode?: string | null;
  authFetch: (input: string, init?: RequestInit) => Promise<Response>;
  onAnswer: (answer: string, promptLabel: string) => void;
  onClose?: () => void;
};

const COLORS = ["#0f172a", "#1d4ed8", "#dc2626", "#15803d", "#7c3aed"];

function drawBackground(ctx: CanvasRenderingContext2D, w: number, h: number, bg: BgKind) {
  ctx.save();
  ctx.fillStyle = "#ffffff";
  ctx.fillRect(0, 0, w, h);
  if (bg === "grid") {
    ctx.strokeStyle = "#e2e8f0";
    ctx.lineWidth = 1;
    for (let x = 24; x < w; x += 24) {
      ctx.beginPath();
      ctx.moveTo(x, 0);
      ctx.lineTo(x, h);
      ctx.stroke();
    }
    for (let y = 24; y < h; y += 24) {
      ctx.beginPath();
      ctx.moveTo(0, y);
      ctx.lineTo(w, y);
      ctx.stroke();
    }
  } else if (bg === "lined") {
    ctx.strokeStyle = "#cbd5e1";
    ctx.lineWidth = 1;
    for (let y = 32; y < h; y += 32) {
      ctx.beginPath();
      ctx.moveTo(0, y);
      ctx.lineTo(w, y);
      ctx.stroke();
    }
  }
  ctx.restore();
}

function drawStroke(ctx: CanvasRenderingContext2D, stroke: Stroke) {
  if (stroke.points.length === 0) return;
  ctx.save();
  ctx.lineCap = "round";
  ctx.lineJoin = "round";
  ctx.strokeStyle = stroke.tool === "eraser" ? "#ffffff" : stroke.color;
  ctx.globalAlpha = stroke.tool === "highlighter" ? 0.35 : 1;
  ctx.lineWidth = stroke.tool === "eraser" ? stroke.size * 4 : stroke.tool === "highlighter" ? stroke.size * 3 : stroke.size;
  ctx.beginPath();
  ctx.moveTo(stroke.points[0].x, stroke.points[0].y);
  for (let i = 1; i < stroke.points.length; i += 1) {
    ctx.lineTo(stroke.points[i].x, stroke.points[i].y);
  }
  if (stroke.points.length === 1) {
    ctx.lineTo(stroke.points[0].x + 0.1, stroke.points[0].y + 0.1);
  }
  ctx.stroke();
  ctx.restore();
}

export default function InteractiveWhiteboard({
  bookId,
  gradeNumber,
  majorCode,
  authFetch,
  onAnswer,
  onClose,
}: InteractiveWhiteboardProps) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const drawingRef = useRef(false);
  const currentStrokeRef = useRef<Stroke | null>(null);

  const [strokes, setStrokes] = useState<Stroke[]>([]);
  const [tool, setTool] = useState<ToolKind>("pen");
  const [color, setColor] = useState<string>(COLORS[0]);
  const [size, setSize] = useState<number>(3);
  const [bg, setBg] = useState<BgKind>("grid");
  const [note, setNote] = useState<string>("");
  const [submitting, setSubmitting] = useState(false);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  const redraw = useCallback(
    (list: Stroke[], active?: Stroke | null) => {
      const canvas = canvasRef.current;
      if (!canvas) return;
      const ctx = canvas.getContext("2d");
      if (!ctx) return;
      drawBackground(ctx, canvas.width, canvas.height, bg);
      for (const st of list) drawStroke(ctx, st);
      if (active) drawStroke(ctx, active);
    },
    [bg],
  );

  useEffect(() => {
    redraw(strokes);
  }, [redraw, strokes]);

  const toCanvasPoint = (event: React.PointerEvent<HTMLCanvasElement>): Point => {
    const canvas = canvasRef.current;
    if (!canvas) return { x: 0, y: 0 };
    const rect = canvas.getBoundingClientRect();
    const scaleX = canvas.width / Math.max(1, rect.width);
    const scaleY = canvas.height / Math.max(1, rect.height);
    return {
      x: (event.clientX - rect.left) * scaleX,
      y: (event.clientY - rect.top) * scaleY,
    };
  };

  const handlePointerDown = (event: React.PointerEvent<HTMLCanvasElement>) => {
    event.currentTarget.setPointerCapture?.(event.pointerId);
    drawingRef.current = true;
    const st: Stroke = { tool, color, size, points: [toCanvasPoint(event)] };
    currentStrokeRef.current = st;
    redraw(strokes, st);
  };

  const handlePointerMove = (event: React.PointerEvent<HTMLCanvasElement>) => {
    if (!drawingRef.current || !currentStrokeRef.current) return;
    currentStrokeRef.current.points.push(toCanvasPoint(event));
    redraw(strokes, currentStrokeRef.current);
  };

  const handlePointerUp = () => {
    if (!drawingRef.current || !currentStrokeRef.current) return;
    const finished = currentStrokeRef.current;
    drawingRef.current = false;
    currentStrokeRef.current = null;
    setStrokes((prev) => [...prev, finished]);
  };

  const handleSendToVision = async () => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    setSubmitting(true);
    setStatusMsg(null);
    try {
      const blob = await new Promise<Blob | null>((resolve) => {
        if (typeof canvas.toBlob === "function") {
          canvas.toBlob((b) => resolve(b), "image/png");
        } else {
          resolve(null);
        }
      });
      if (!blob) {
        setStatusMsg("مرورگر امکان خروجی تصویر تخته سفید را نداد.");
        return;
      }
      const form = new FormData();
      form.append("image", blob, "whiteboard.png");
      form.append("grade_number", String(gradeNumber));
      form.append("book_id", String(bookId));
      form.append("mode", "problem_solver");
      if (majorCode) form.append("major_code", majorCode);
      if (note.trim()) form.append("question", note.trim());

      const res = await authFetch("/api/v1/tutor/ask-image", {
        method: "POST",
        body: form,
      });
      const data = (await res.json().catch(() => ({}))) as {
        answer?: string;
        detail?: string;
        extracted_text?: string;
      };
      if (!res.ok) {
        setStatusMsg(data.detail ?? "ارسال تصویر به حلّال تصویری ناموفق بود.");
        return;
      }
      const label = note.trim()
        ? `🧩 [تخته سفید] ${note.trim()}`
        : "🧩 [تصویر تخته سفید ارسال‌شده برای حل]";
      onAnswer(data.answer || data.extracted_text || "پاسخ دریافت شد.", label);
      setStatusMsg("تصویر تخته سفید با موفقیت تحلیل شد و در گفتگو ثبت گردید.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div
      dir="rtl"
      data-testid="interactive-whiteboard"
      style={{
        border: "1px solid rgba(37,99,235,0.28)",
        borderRadius: 12,
        padding: 12,
        background: "var(--surface-card, rgba(255,255,255,0.92))",
        display: "grid",
        gap: 10,
      }}
    >
      <div style={{ display: "flex", flexWrap: "wrap", gap: 6, alignItems: "center", justifyContent: "space-between" }}>
        <strong style={{ fontSize: 13.5 }}>تخته سفید تعاملی (ارسال به Vision Solver)</strong>
        <div style={{ display: "flex", flexWrap: "wrap", gap: 6, alignItems: "center" }}>
          <button
            type="button"
            className={tool === "pen" ? "btn-primary" : "btn-ghost"}
            onClick={() => setTool("pen")}
            aria-label="قلم"
          >
            <PenTool size={14} /> قلم
          </button>
          <button
            type="button"
            className={tool === "highlighter" ? "btn-primary" : "btn-ghost"}
            onClick={() => setTool("highlighter")}
            aria-label="ماژیک هایلایت"
          >
            هایلایت
          </button>
          <button
            type="button"
            className={tool === "eraser" ? "btn-primary" : "btn-ghost"}
            onClick={() => setTool("eraser")}
            aria-label="پاک‌کن"
          >
            <Eraser size={14} /> پاک‌کن
          </button>
          <button
            type="button"
            className="btn-ghost"
            onClick={() => setBg((b) => (b === "grid" ? "lined" : b === "lined" ? "plain" : "grid"))}
            aria-label="تغییر پس‌زمینه تخته"
          >
            <Grid3X3 size={14} /> {bg === "grid" ? "شطرنجی" : bg === "lined" ? "خط‌دار" : "ساده"}
          </button>
          <button
            type="button"
            className="btn-ghost"
            disabled={strokes.length === 0}
            onClick={() => setStrokes((prev) => prev.slice(0, -1))}
            aria-label="بازگشت یک مرحله"
          >
            <Undo2 size={14} />
          </button>
          <button
            type="button"
            className="btn-ghost"
            disabled={strokes.length === 0}
            onClick={() => setStrokes([])}
            aria-label="پاک کردن کل تخته"
          >
            <Trash2 size={14} />
          </button>
          {onClose ? (
            <button type="button" className="btn-ghost" onClick={onClose}>
              بستن
            </button>
          ) : null}
        </div>
      </div>

      <div style={{ display: "flex", flexWrap: "wrap", gap: 8, alignItems: "center" }}>
        {COLORS.map((c) => (
          <button
            key={c}
            type="button"
            aria-label={`رنگ ${c}`}
            onClick={() => {
              setColor(c);
              if (tool === "eraser") setTool("pen");
            }}
            style={{
              width: 22,
              height: 22,
              borderRadius: 999,
              background: c,
              border: color === c ? "2px solid #f59e0b" : "1px solid rgba(0,0,0,0.25)",
              cursor: "pointer",
            }}
          />
        ))}
        <label style={{ fontSize: 12, display: "inline-flex", alignItems: "center", gap: 6 }}>
          ضخامت:
          <input
            type="range"
            min={1}
            max={10}
            value={size}
            onChange={(e) => setSize(Number(e.target.value))}
          />
        </label>
      </div>

      <canvas
        ref={canvasRef}
        width={680}
        height={320}
        onPointerDown={handlePointerDown}
        onPointerMove={handlePointerMove}
        onPointerUp={handlePointerUp}
        onPointerCancel={handlePointerUp}
        style={{
          width: "100%",
          height: 240,
          borderRadius: 8,
          border: "1px solid rgba(15,23,42,0.18)",
          touchAction: "none",
          cursor: tool === "eraser" ? "cell" : "crosshair",
          background: "#ffffff",
        }}
      />

      <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
        <input
          type="text"
          value={note}
          onChange={(e) => setNote(e.target.value)}
          placeholder="توضیح یا پرسش کوتاه روی تصویر (اختیاری)…"
          aria-label="توضیح تخته سفید"
          style={{ flex: 1, minWidth: 160, padding: "6px 10px", borderRadius: 8, border: "1px solid rgba(0,0,0,0.2)" }}
        />
        <button
          type="button"
          className="btn-primary"
          disabled={submitting || strokes.length === 0}
          onClick={() => void handleSendToVision()}
          style={{ display: "inline-flex", alignItems: "center", gap: 6 }}
        >
          <Send size={14} /> {submitting ? "در حال تحلیل…" : "ارسال به حلّال تصویری"}
        </button>
      </div>

      {statusMsg ? (
        <div role="status" style={{ fontSize: 12, opacity: 0.85 }}>
          {statusMsg}
        </div>
      ) : null}
    </div>
  );
}
