import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import AdminInfrastructureCards from "@/components/AdminInfrastructureCards";

describe("AdminInfrastructureCards (T2.2 & T2.3)", () => {
  beforeEach(() => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        if (url === "/api/v1/admin/settings/infrastructure") {
          return new Response(
            JSON.stringify({
              storage: {
                backend: "s3",
                local_root: "/app/storage",
                s3_endpoint_url: "https://minio.local:9000",
                s3_bucket: "darsyar-prod",
                s3_region: "ir-thr-at1",
                s3_key_prefix: "darsyar",
                s3_force_path_style: true,
                s3_configured: true,
                has_s3_credentials: true,
              },
              upload_scanner: {
                mode: "strict",
                enabled: true,
                host: "clamav",
                port: 3310,
                socket_path: null,
                target: "clamav:3310",
                timeout_seconds: 5,
              },
            }),
            { status: 200, headers: { "Content-Type": "application/json" } }
          );
        }
        if (url === "/api/v1/admin/settings/test-storage" && init?.method === "POST") {
          return new Response(
            JSON.stringify({ ok: true, backend: "s3", latency_ms: 14.2, detail: "اتصال به سطل S3 برقرار است." }),
            { status: 200, headers: { "Content-Type": "application/json" } }
          );
        }
        if (url === "/api/v1/admin/settings/test-clamav" && init?.method === "POST") {
          return new Response(
            JSON.stringify({ ok: false, mode: "strict", detail: "اتصال به ClamAV برقرار نشد." }),
            { status: 200, headers: { "Content-Type": "application/json" } }
          );
        }
        return new Response("{}", { status: 404 });
      })
    );
  });

  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  it("displays active storage & ClamAV status and executes live test buttons", async () => {
    const user = userEvent.setup();
    render(<AdminInfrastructureCards authHeaders={{ Authorization: "Bearer adm-tok" }} />);

    await waitFor(() => {
      expect(screen.getByText("darsyar-prod")).toBeInTheDocument();
      expect(screen.getByText("clamav:3310")).toBeInTheDocument();
    });

    await user.click(screen.getByRole("button", { name: /تست اتصال ذخیره‌سازی/ }));
    await waitFor(() => {
      expect(screen.getByText(/اتصال به سطل S3 برقرار است/)).toBeInTheDocument();
    });

    await user.click(screen.getByRole("button", { name: /تست اتصال ClamAV/ }));
    await waitFor(() => {
      expect(screen.getByText(/اتصال به ClamAV برقرار نشد/)).toBeInTheDocument();
    });
  });
});
