#!/usr/bin/env python3
"""Day 7A.4 BLE physical acceptance & diagnostics collector.

Collects backend/BlueZ checks, optional independent Android instrumentation GATT
results, and endurance lifecycle status in a single run without stopping on first
failure or subprocess timeout.

Exit codes:
  0: all required selected checks PASSED (no FAIL, no BLOCKED)
  1: one or more checks FAILED
  2: one or more checks BLOCKED / not executed, with zero FAIL
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path


@dataclass
class CheckResult:
    id: str
    category: str  # backend | bluez_dbus | android_gatt | endurance
    name: str
    status: str  # PASS | FAIL | BLOCKED
    detail: str
    duration_ms: int | None = None


def _http_json(
    url: str,
    method: str = "GET",
    body: dict | None = None,
    *,
    timeout_s: float = 5.0,
) -> tuple[int, dict | None, str | None]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Content-Type": "application/json"} if body is not None else {}
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8")), None
    except urllib.error.HTTPError as exc:
        return exc.code, None, str(exc)
    except Exception as exc:
        return 0, None, str(exc)


def _run_cmd_safe(cmd: list[str], timeout_s: int) -> tuple[int | None, str, str, str | None]:
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_s)
        return proc.returncode, proc.stdout, proc.stderr, None
    except subprocess.TimeoutExpired as exc:
        out = exc.stdout.decode("utf-8", errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
        err = exc.stderr.decode("utf-8", errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
        return None, out, err, f"Command timed out after {timeout_s}s: {' '.join(cmd)}"
    except Exception as exc:
        return None, "", "", str(exc)


def _extract_instrumentation_json(output: str) -> dict | None:
    for line in output.splitlines():
        if "visteon_ble_instrumentation_json=" in line:
            raw = line.split("visteon_ble_instrumentation_json=", 1)[1].strip()
            try:
                return json.loads(raw)
            except Exception:
                pass
        if "VISTEON_BLE_INSTRUMENTATION_JSON:" in line:
            raw = line.split("VISTEON_BLE_INSTRUMENTATION_JSON:", 1)[1].strip()
            try:
                return json.loads(raw)
            except Exception:
                pass
    match = re.search(r'(\{"suite":"IndependentBleGattInstrumentationTest","results":\[.*\]\})', output)
    if match:
        try:
            return json.loads(match.group(1))
        except Exception:
            return None
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description="Visteon BLE physical acceptance runner")
    parser.add_argument("base_url_pos", nargs="?", default=None, help="Optional positional backend base URL")
    parser.add_argument("--base-url", default=None, help="Backend base URL (default http://127.0.0.1:8000)")
    parser.add_argument("--run-android-client", action="store_true", help="Execute independent Android instrumentation BLE client via adb")
    parser.add_argument("--adb-serial", default=None, help="Optional ADB device serial")
    parser.add_argument("--cycles", type=int, default=1, help="Connection cycles for independent Android client")
    parser.add_argument("--instrument-timeout", type=int, default=90, help="Timeout (seconds) for adb instrumentation run")
    parser.add_argument("--json-out", default="-", help="Path to write JSON report, or '-' for none (default '-' prints summary only)")
    args = parser.parse_args()

    base_url = args.base_url or args.base_url_pos or "http://127.0.0.1:8000"
    results: list[CheckResult] = []

    # A1: Backend health endpoint (HTTP 200 alone does NOT prove BLE works)
    code, health, err = _http_json(f"{base_url}/api/health")
    if code != 200 or not isinstance(health, dict):
        results.append(CheckResult("A1", "backend", "Backend /api/health", "FAIL", f"HTTP {code}: {err}"))
        health = {}
    else:
        results.append(
            CheckResult(
                "A1",
                "backend",
                "Backend /api/health (HTTP only, not BLE proof)",
                "PASS",
                f"source_mode={health.get('source_mode')}",
            )
        )

    ble = health.get("ble") if isinstance(health.get("ble"), dict) else {}
    ble_running = bool(ble.get("running"))
    ble_adv = bool(ble.get("advertising"))
    android_conn = bool(ble.get("android_connected"))

    # A2: BlueZ GATT & Advertising active
    results.append(
        CheckResult(
            "A2",
            "backend",
            "BlueZ GATT & Advertising active",
            "PASS" if (ble_running and ble_adv) else ("BLOCKED" if code != 200 else "FAIL"),
            f"running={ble_running}, advertising={ble_adv}",
        )
    )

    # A3: BlueZ D-Bus adapter & expected vs observed GATT DB
    if shutil.which("busctl"):
        rc, out, err_s, timeout_err = _run_cmd_safe(["busctl", "introspect", "org.bluez", "/org/bluez/hci0"], 5)
        if timeout_err:
            results.append(CheckResult("A3", "bluez_dbus", "BlueZ hci0 D-Bus introspection", "FAIL", timeout_err))
        else:
            ok_bluez = rc == 0 and "GattManager1" in out and "LEAdvertisingManager1" in out
            results.append(
                CheckResult(
                    "A3",
                    "bluez_dbus",
                    "BlueZ hci0 GattManager1 & LEAdvertisingManager1",
                    "PASS" if ok_bluez else "FAIL",
                    "Available" if ok_bluez else (err_s.strip()[:120] or f"rc={rc}"),
                )
            )
    else:
        results.append(CheckResult("A3", "bluez_dbus", "BlueZ hci0 D-Bus check", "BLOCKED", "busctl not available on this OS"))

    # A4-A6: Backend session state & PING/GET_SYNC (android_connected=false does NOT prove no physical BLE link exists)
    if not android_conn:
        results.append(
            CheckResult(
                "A4",
                "backend",
                "Backend active BLE session state",
                "BLOCKED",
                "backend android_connected=false (no authorized telemetry session recorded; does not prove absence of physical LE link)",
            )
        )
        results.append(CheckResult("A5", "backend", "Backend BLE PING command RTT", "BLOCKED", "Requires authorized backend BLE session"))
        results.append(CheckResult("A6", "backend", "Backend BLE GET_SYNC command", "BLOCKED", "Requires authorized backend BLE session"))
    else:
        results.append(
            CheckResult(
                "A4",
                "backend",
                "Backend active BLE session state",
                "PASS",
                f"notify_subscribed={ble.get('notify_subscribed')}, mtu={ble.get('negotiated_mtu')}",
            )
        )
        for cid, cmd in (("A5", "PING"), ("A6", "GET_SYNC")):
            # Give the backend time to return its own 5-second GATT command timeout.
            c_code, c_body, c_err = _http_json(
                f"{base_url}/api/diag/ble-command",
                method="POST",
                body={"cmd": cmd},
                timeout_s=10.0,
            )
            if c_code == 200 and isinstance(c_body, dict) and c_body.get("ok"):
                rtt = (c_body.get("data") or {}).get("rtt_ms")
                results.append(CheckResult(cid, "backend", f"Backend BLE {cmd}", "PASS", f"rtt_ms={rtt}"))
            else:
                results.append(CheckResult(cid, "backend", f"Backend BLE {cmd}", "FAIL", f"code={c_code} body={c_body} err={c_err}"))

    # G1-G9: Independent Android instrumentation BLE client
    if args.run_android_client:
        adb_bin = shutil.which("adb")
        if not adb_bin:
            results.append(CheckResult("G0", "android_gatt", "Independent Android BLE client", "BLOCKED", "adb not found on PATH"))
        else:
            cmd = [adb_bin]
            if args.adb_serial:
                cmd.extend(["-s", args.adb_serial])
            cmd.extend([
                "shell", "am", "instrument", "-w", "-r",
                "-e", "class", "org.maplibre.navigation.android.example.visteon.ble.IndependentBleGattInstrumentationTest",
                "-e", "ble_cycles", str(max(1, args.cycles)),
                "org.maplibre.navigation.android.example.test/androidx.test.runner.AndroidJUnitRunner",
            ])
            rc, out, err_s, timeout_err = _run_cmd_safe(cmd, args.instrument_timeout)
            if timeout_err:
                results.append(CheckResult("G0", "android_gatt", "Independent Android BLE client", "FAIL", timeout_err))
            else:
                parsed = _extract_instrumentation_json(out + "\n" + err_s)
                if parsed and isinstance(parsed.get("results"), list):
                    for item in parsed["results"]:
                        results.append(
                            CheckResult(
                                id=str(item.get("id", "G?")),
                                category="android_gatt",
                                name=str(item.get("name", "Android GATT step")),
                                status=str(item.get("status", "FAIL")),
                                detail=str(item.get("detail", "")),
                                duration_ms=item.get("duration_ms"),
                            )
                        )
                else:
                    results.append(
                        CheckResult(
                            "G0",
                            "android_gatt",
                            "Independent Android BLE client",
                            "FAIL" if rc != 0 else "BLOCKED",
                            f"No structured JSON output from instrumentation (rc={rc}): {(err_s or out).strip()[:200]}",
                        )
                    )
    else:
        results.append(
            CheckResult(
                "G0",
                "android_gatt",
                "Independent Android BLE client",
                "BLOCKED",
                "Not executed (pass --run-android-client with connected Realme phone & test APK installed)",
            )
        )

    # E1-E3: Endurance & hardware-dependent lifecycle targets
    results.append(
        CheckResult(
            "E1",
            "endurance",
            "Backend restart without bond removal (10 cycles)",
            "BLOCKED",
            "Manual/hardware-dependent: restart backend service 10x and verify reconnect without re-pairing",
        )
    )
    results.append(
        CheckResult(
            "E2",
            "endurance",
            "Bluetooth adapter toggle without bond removal (10 cycles)",
            "BLOCKED",
            "Manual/hardware-dependent: toggle phone/adapter Bluetooth off/on 10x and verify bonded reconnect",
        )
    )
    results.append(
        CheckResult(
            "E3",
            "endurance",
            "Sustained 30-min mixed traffic & throughput measurement",
            "BLOCKED",
            "Manual/hardware-dependent: run 30-min mixed telemetry/route/artwork/command soak with btmon",
        )
    )

    summary = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "base_url": base_url,
        "counts": {
            "pass": sum(1 for r in results if r.status == "PASS"),
            "fail": sum(1 for r in results if r.status == "FAIL"),
            "blocked": sum(1 for r in results if r.status == "BLOCKED"),
        },
        "results": [asdict(r) for r in results],
    }

    if args.json_out and args.json_out != "-":
        Path(args.json_out).write_text(json.dumps(summary, indent=2), encoding="utf-8")

    print("\n=== Visteon BLE Acceptance Runner ===")
    for r in results:
        dur = f" ({r.duration_ms}ms)" if r.duration_ms is not None else ""
        print(f"[{r.status:7s}] {r.id:3s} [{r.category}] {r.name}{dur}: {r.detail}")
    print(
        f"\nSummary: PASS={summary['counts']['pass']} FAIL={summary['counts']['fail']} BLOCKED={summary['counts']['blocked']}"
    )

    if summary["counts"]["fail"] > 0:
        return 1
    if summary["counts"]["blocked"] > 0:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
