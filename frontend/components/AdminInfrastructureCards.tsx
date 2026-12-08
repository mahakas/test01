"use client";

import { useCallback, useEffect, useState } from "react";
import { api, ApiError } from "@/lib/apiClient";
import { CheckCircle2, HardDrive, LoaderCircle, RefreshCw, ShieldAlert, ShieldCheck, XCircle } from "lucide-react";
import { buttonClass, cardClass } from "@/components/ui";

export type StorageConfigSummary = {
  backend: "local" | "s3";
  local_root: string;
  s3_endpoint_url: string | null;
  s3_bucket: string | null;
  s3_region: string;
  s3_key_prefix: string;
  s3_force_path_style: boolean;
  s3_configured: boolean;
  has_s3_credentials: boolean;
};

export type ClamAvConfigSummary = {
  mode: "off" | "warn" | "strict";
  enabled: boolean;
  host: string;
  port: number;
  socket_path: string | null;
  target: string;
  timeout_seconds: number;
};

export type InfrastructureStatusPayload = {
  storage: StorageConfigSummary;
  upload_scanner: ClamAvConfigSummary;
};

type ProbeResult = {
  ok: boolean;
  detail: string;
  latency_ms?: number;
};

type AdminInfrastructureCardsProps = {
  authHeaders: Record<string, string>;
};

export default function AdminInfrastructureCards({ authHeaders }: AdminInfrastructureCardsProps) {
  const [status, setStatus] = useState<InfrastructureStatusPayload | null>(null);
  const [loading, setLoading] = useState(true);
  const [unavailable, setUnavailable] = useState(false);

  const [testingStorage, setTestingStorage] = useState(false);
  const [storageProbe, setStorageProbe] = useState<ProbeResult | null>(null);

  const [testingClamAv, setTestingClamAv] = useState(false);
  const [clamAvProbe, setClamAvProbe] = useState<ProbeResult | null>(null);

  const loadStatus = useCallback(async () => {
    setLoading(true);
    try {
      let data: InfrastructureStatusPayload;
      try {
        data = await api.get<InfrastructureStatusPayload>("/api/v1/admin/settings/infrastructure", {
          headers: authHeaders,
        });
      } catch {
        setUnavailable(true);
        return;
      }
      if (!data?.storage || !data?.upload_scanner) {
        setUnavailable(true);
        return;
      }
      setStatus(data);
      setUnavailable(false);
    } catch {
      setUnavailable(true);
    } finally {
      setLoading(false);
    }
  }, [authHeaders]);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      void loadStatus();
    }, 0);
    return () => window.clearTimeout(timer);
  }, [loadStatus]);

  const handleTestStorage = async () => {
    setTestingStorage(true);
    setStorageProbe(null);
    try {
      let payload: Partial<ProbeResult> & { detail?: string };
      try {
        payload = await api.post("/api/v1/admin/settings/test-storage", {}, { headers: authHeaders });
      } catch (e) {
        if (e instanceof ApiError && e.kind === "network") {
          setStorageProbe({ ok: false, detail: "خطای شبکه هنگام بررسی اتصال ذخیره‌سازی." });
        } else {
          const errPayload = (e instanceof ApiError ? e.payload : null) as Partial<ProbeResult> & { detail?: string } | null;
          setStorageProbe({
            ok: false,
            detail: errPayload?.detail || "تست اتصال ذخیره‌سازی ناموفق بود.",
            latency_ms: errPayload?.latency_ms,
          });
        }
        return;
      }
      setStorageProbe({
        ok: payload.ok === true,
        detail: payload.detail || "اتصال برقرار است.",
        latency_ms: payload.latency_ms,
      });
    } finally {
      setTestingStorage(false);
    }
  };

  const handleTestClamAv = async () => {
    setTestingClamAv(true);
    setClamAvProbe(null);
    try {
      let payload: Partial<ProbeResult> & { detail?: string };
      try {
        payload = await api.post("/api/v1/admin/settings/test-clamav", {}, { headers: authHeaders });
      } catch (e) {
        if (e instanceof ApiError && e.kind === "network") {
          setClamAvProbe({ ok: false, detail: "خطای شبکه هنگام ارسال PING به ClamAV." });
        } else {
          const errPayload = (e instanceof ApiError ? e.payload : null) as Partial<ProbeResult> & { detail?: string } | null;
          setClamAvProbe({
            ok: false,
            detail: errPayload?.detail || "تست اتصال ClamAV ناموفق بود.",
            latency_ms: errPayload?.latency_ms,
          });
        }
        return;
      }
      setClamAvProbe({
        ok: payload.ok === true,
        detail: payload.detail || "پاسخ PONG دریافت شد.",
        latency_ms: payload.latency_ms,
      });
    } finally {
      setTestingClamAv(false);
    }
  };

  if (unavailable && !status) {
    return null;
  }

  const modeLabel =
    status?.upload_scanner.mode === "strict"
      ? "سخت‌گیرانه (strict — fail-closed)"
      : status?.upload_scanner.mode === "warn"
      ? "هشداردهنده (warn)"
      : "غیرفعال (off — توسعه محلی)";

  return (
    <section className={cardClass("admin")} aria-label="وضعیت ذخیره‌سازی و امنیت آپلود">
      <div className="card-heading">
        <div>
          <h2>ذخیره‌سازی فایل (Local / S3) و اسکنر بدافزار آپلود (ClamAV)</h2>
          <p>
            پیکربندی خواندنی از متغیرهای محیطی سرور (<code>STORAGE_BACKEND</code> و{" "}
            <code>CLAMAV_MODE</code>) همراه با تست زندهٔ سلامت اتصال.
          </p>
        </div>
        <button
          type="button"
          className={buttonClass("outline")}
          onClick={() => void loadStatus()}
          disabled={loading}
        >
          {loading ? <LoaderCircle className="spin" size={14} /> : <RefreshCw size={14} />}
          <span>بروزرسانی</span>
        </button>
      </div>

      {loading && !status ? (
        <div className="review-loading">
          <LoaderCircle className="spin" size={16} />
          <span>در حال خواندن وضعیت زیرساخت…</span>
        </div>
      ) : status ? (
        <div className="form-row" style={{ gap: 16, alignItems: "stretch" }}>
          {/* Storage backend card */}
          <div
            className="form-field"
            style={{
              padding: 14,
              borderRadius: 12,
              border: "1px solid var(--border, #e2e8f0)",
              gap: 10,
            }}
          >
            <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 8 }}>
              <strong style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                <HardDrive size={16} />
                ذخیره‌سازی فایل و اشیا
              </strong>
              <span className="step-badge" dir="ltr">
                {status.storage.backend.toUpperCase()}
              </span>
            </div>

            {status.storage.backend === "s3" ? (
              <div style={{ fontSize: "0.86rem", opacity: 0.85, lineHeight: 1.7 }}>
                <div>
                  Endpoint: <code dir="ltr">{status.storage.s3_endpoint_url ?? "—"}</code>
                </div>
                <div>
                  Bucket: <code dir="ltr">{status.storage.s3_bucket ?? "—"}</code> (منطقه{" "}
                  <code dir="ltr">{status.storage.s3_region}</code>)
                </div>
                <div>
                  پیشوند کلید: <code dir="ltr">{status.storage.s3_key_prefix || "—"}</code> · کلیدهای
                  دسترسی: {status.storage.has_s3_credentials ? "تنظیم شده" : "ناقص"}
                </div>
              </div>
            ) : (
              <div style={{ fontSize: "0.86rem", opacity: 0.85, lineHeight: 1.7 }}>
                <div>حالت فعال: دیسک محلی (پیش‌فرض توسعه)</div>
                <div>
                  مسیر ریشه: <code dir="ltr">{status.storage.local_root}</code>
                </div>
                <div>
                  تنظیمات S3 جایگزین: {status.storage.s3_configured ? "آمادهٔ فعال‌سازی" : "تنظیم نشده"}
                </div>
              </div>
            )}

            <div>
              <button
                type="button"
                className={buttonClass("outline")}
                onClick={() => void handleTestStorage()}
                disabled={testingStorage}
              >
                {testingStorage ? <LoaderCircle className="spin" size={14} /> : <HardDrive size={14} />}
                <span>تست اتصال ذخیره‌سازی</span>
              </button>
            </div>

            {storageProbe && (
              <div
                role="status"
                className={storageProbe.ok ? "success-note" : "inline-error"}
                style={{ display: "flex", alignItems: "center", gap: 6, fontSize: "0.84rem" }}
              >
                {storageProbe.ok ? <CheckCircle2 size={15} /> : <XCircle size={15} />}
                <span>{storageProbe.detail}</span>
              </div>
            )}
          </div>

          {/* ClamAV scanner card */}
          <div
            className="form-field"
            style={{
              padding: 14,
              borderRadius: 12,
              border: "1px solid var(--border, #e2e8f0)",
              gap: 10,
            }}
          >
            <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 8 }}>
              <strong style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                {status.upload_scanner.mode === "strict" ? (
                  <ShieldCheck size={16} />
                ) : (
                  <ShieldAlert size={16} />
                )}
                اسکنر بدافزار آپلود (ClamAV)
              </strong>
              <span className="step-badge" dir="ltr">
                {status.upload_scanner.mode.toUpperCase()}
              </span>
            </div>

            <div style={{ fontSize: "0.86rem", opacity: 0.85, lineHeight: 1.7 }}>
              <div>وضعیت سیاست: {modeLabel}</div>
              <div>
                نشانی daemon: <code dir="ltr">{status.upload_scanner.target}</code>
              </div>
              <div>
                تایم‌اوت اسکن: <code dir="ltr">{status.upload_scanner.timeout_seconds}s</code>
              </div>
            </div>

            <div>
              <button
                type="button"
                className={buttonClass("outline")}
                onClick={() => void handleTestClamAv()}
                disabled={testingClamAv}
              >
                {testingClamAv ? <LoaderCircle className="spin" size={14} /> : <ShieldCheck size={14} />}
                <span>تست اتصال ClamAV</span>
              </button>
            </div>

            {clamAvProbe && (
              <div
                role="status"
                className={clamAvProbe.ok ? "success-note" : "inline-error"}
                style={{ display: "flex", alignItems: "center", gap: 6, fontSize: "0.84rem" }}
              >
                {clamAvProbe.ok ? <CheckCircle2 size={15} /> : <XCircle size={15} />}
                <span>{clamAvProbe.detail}</span>
              </div>
            )}
          </div>
        </div>
      ) : null}
    </section>
  );
}
