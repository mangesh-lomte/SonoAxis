import os
import time
import shutil
import tempfile
import subprocess
import logging
from typing import Dict, Any, Optional

from backend.app.core.config import settings
from backend.app.export.preview_service import PreviewService

logger = logging.getLogger("sonovoice.export.pdf")

WINDOWS_EDGE_PATHS = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
]
WINDOWS_CHROME_PATHS = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
]
POSIX_BROWSER_COMMANDS = (
    "microsoft-edge",
    "microsoft-edge-stable",
    "google-chrome",
    "google-chrome-stable",
    "chromium",
    "chromium-browser",
)
POSIX_BROWSER_PATHS = (
    "/usr/bin/microsoft-edge",
    "/usr/bin/microsoft-edge-stable",
    "/usr/bin/google-chrome",
    "/usr/bin/google-chrome-stable",
    "/usr/bin/chromium",
    "/usr/bin/chromium-browser",
)


def _classify_renderer_name(executable_path: Optional[str]) -> Optional[str]:
    if not executable_path:
        return None
    name = os.path.basename(executable_path).lower()
    if "edge" in name:
        return "Microsoft Edge Headless"
    if "chromium" in name:
        return "Chromium Headless"
    if "chrome" in name:
        return "Google Chrome Headless"
    return "Headless Browser"


def _resolve_configured_browser(configured: str) -> Optional[str]:
    if os.path.isfile(configured):
        return configured
    if os.path.sep not in configured and (os.path.altsep is None or os.path.altsep not in configured):
        resolved = shutil.which(configured)
        if resolved and os.path.isfile(resolved):
            return resolved
    return None


class PDFExportService:
    @classmethod
    def discover_browser(cls) -> Dict[str, Any]:
        """Discovers a headless PDF browser executable across Windows and POSIX hosts."""
        configured = settings.PDF_BROWSER_PATH
        if configured:
            resolved = _resolve_configured_browser(configured)
            if resolved:
                return {
                    "available": True,
                    "ready": True,
                    "path": resolved,
                    "renderer_name": _classify_renderer_name(resolved),
                    "source": "config",
                    "reason": "Headless PDF renderer ready (configured).",
                }
            return {
                "available": False,
                "ready": False,
                "path": None,
                "renderer_name": None,
                "source": "config",
                "reason": "Headless PDF renderer unavailable: configured PDF_BROWSER_PATH was not found.",
            }

        if os.name == "nt":
            candidates = (
                WINDOWS_EDGE_PATHS
                + [shutil.which("msedge") or "", shutil.which("chrome") or ""]
                + WINDOWS_CHROME_PATHS
                + [shutil.which("chromium") or ""]
            )
            for p in candidates:
                if p and os.path.isfile(p):
                    return {
                        "available": True,
                        "ready": True,
                        "path": p,
                        "renderer_name": _classify_renderer_name(p),
                        "source": "windows_discovery",
                        "reason": "Headless PDF renderer ready.",
                    }
        else:
            for cmd in POSIX_BROWSER_COMMANDS:
                resolved = shutil.which(cmd)
                if resolved and os.path.isfile(resolved):
                    return {
                        "available": True,
                        "ready": True,
                        "path": resolved,
                        "renderer_name": _classify_renderer_name(resolved),
                        "source": "path",
                        "reason": "Headless PDF renderer ready.",
                    }
            for p in POSIX_BROWSER_PATHS:
                if os.path.isfile(p):
                    return {
                        "available": True,
                        "ready": True,
                        "path": p,
                        "renderer_name": _classify_renderer_name(p),
                        "source": "posix_default",
                        "reason": "Headless PDF renderer ready.",
                    }

        return {
            "available": False,
            "ready": False,
            "path": None,
            "renderer_name": None,
            "source": "none",
            "reason": "No supported headless Chromium/Edge/Chrome browser found.",
        }

    @classmethod
    def get_edge_path(cls) -> Optional[str]:
        return cls.discover_browser()["path"]

    @classmethod
    def get_status(cls) -> Dict[str, Any]:
        """Returns public PDF renderer readiness without exposing full filesystem paths."""
        info = cls.discover_browser()
        edge_override = cls.get_edge_path()
        if edge_override and not info["available"] and info["source"] != "config":
            return {
                "available": True,
                "ready": True,
                "renderer_name": _classify_renderer_name(edge_override),
                "source": "override",
                "reason": "Headless PDF renderer ready.",
            }
        return {
            "available": info["available"],
            "ready": info["ready"],
            "renderer_name": info["renderer_name"],
            "source": info["source"],
            "reason": info["reason"],
        }

    @classmethod
    def is_available(cls) -> bool:
        return cls.get_edge_path() is not None

    @staticmethod
    def _is_pdf_output_complete(pdf_path: str) -> bool:
        if not os.path.exists(pdf_path):
            return False
        size = os.path.getsize(pdf_path)
        if size < 16:
            return False
        try:
            with open(pdf_path, "rb") as f_pdf:
                header = f_pdf.read(5)
                if header != b"%PDF-":
                    return False
                f_pdf.seek(max(0, size - 64))
                tail = f_pdf.read(64)
            return b"%%EOF" in tail
        except OSError:
            return False

    @staticmethod
    def _read_text_safe(path: str) -> str:
        if not os.path.exists(path):
            return ""
        try:
            with open(path, "rb") as f_in:
                return f_in.read().decode("utf-8", errors="replace")
        except OSError:
            return ""

    @classmethod
    def generate_pdf(cls, report_data: Dict[str, Any], timeout_seconds: int = 45) -> bytes:
        """
        Converts canonical report HTML to PDF via headless Edge, Chrome, or Chromium.
        Ensures US Letter geometry with zero cloud dependencies.
        """
        browser_exe = cls.get_edge_path()
        if not browser_exe:
            raise RuntimeError(cls.get_status()["reason"])

        html_content = PreviewService.render_html(report_data)

        # Temporary files for HTML source, PDF output, and isolated headless browser profile
        with tempfile.NamedTemporaryFile(suffix=".html", delete=False, mode="w", encoding="utf-8") as f_html:
            f_html.write(html_content)
            html_temp_path = f_html.name

        pdf_temp_path = html_temp_path.replace(".html", ".pdf")
        err_temp_path = html_temp_path.replace(".html", ".browser.err.log")
        browser_profile_dir = tempfile.mkdtemp(prefix="sonoaxis_edge_profile_")

        try:
            cmd = [
                browser_exe,
                "--headless",
                "--disable-gpu",
                "--no-first-run",
                "--no-default-browser-check",
                "--noerrdialogs",
                "--disable-background-networking",
                "--disable-extensions",
                "--disable-sync",
                "--no-pdf-header-footer",
                f"--user-data-dir={browser_profile_dir}",
                f"--print-to-pdf={pdf_temp_path}",
                html_temp_path
            ]
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
            started_at = time.monotonic()
            pdf_ready_at: Optional[float] = None
            terminated_after_complete = False
            returncode: Optional[int] = None

            # Use file-backed stderr and poll Popen so post-write Edge teardown hangs cannot stall export.
            with open(err_temp_path, "wb") as f_err:
                proc = subprocess.Popen(
                    cmd,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=f_err,
                    creationflags=creationflags,
                )
                while True:
                    returncode = proc.poll()
                    if returncode is not None:
                        break

                    now = time.monotonic()
                    if pdf_ready_at is None:
                        err_so_far = cls._read_text_safe(err_temp_path)
                        if "bytes written to file" in err_so_far and cls._is_pdf_output_complete(pdf_temp_path):
                            pdf_ready_at = now
                    elif now - pdf_ready_at >= 2.0:
                        logger.warning(
                            "Edge finished writing PDF output cleanly but stalled during process teardown; terminating helper."
                        )
                        proc.terminate()
                        try:
                            proc.wait(timeout=2.0)
                        except subprocess.TimeoutExpired:
                            proc.kill()
                            proc.wait(timeout=2.0)
                        terminated_after_complete = True
                        break

                    if now - started_at >= timeout_seconds:
                        proc.kill()
                        proc.wait(timeout=2.0)
                        err_msg = cls._read_text_safe(err_temp_path)
                        logger.error(
                            f"Edge headless PDF timed out after {timeout_seconds}s "
                            f"(pdf_exists={os.path.exists(pdf_temp_path)}): {err_msg}"
                        )
                        raise subprocess.TimeoutExpired(cmd, timeout_seconds)

                    time.sleep(0.05)

            if not terminated_after_complete and returncode != 0:
                err_msg = cls._read_text_safe(err_temp_path)
                logger.error(f"Headless browser PDF conversion failed (code {returncode}): {err_msg}")
                raise RuntimeError(f"Headless PDF generation failed with exit code {returncode}")

            if not os.path.exists(pdf_temp_path) or os.path.getsize(pdf_temp_path) == 0:
                raise RuntimeError("Headless browser produced empty or missing PDF output.")

            with open(pdf_temp_path, "rb") as f_pdf:
                pdf_bytes = f_pdf.read()

            return pdf_bytes

        finally:
            for p in (html_temp_path, pdf_temp_path, err_temp_path):
                if os.path.exists(p):
                    try:
                        os.remove(p)
                    except Exception:
                        pass
            if os.path.exists(browser_profile_dir):
                try:
                    shutil.rmtree(browser_profile_dir, ignore_errors=True)
                except Exception:
                    pass
