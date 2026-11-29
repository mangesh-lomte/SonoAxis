import os
import time
import shutil
import tempfile
import subprocess
import logging
from typing import Dict, Any, Optional

from backend.app.export.preview_service import PreviewService

logger = logging.getLogger("sonovoice.export.pdf")

EDGE_SEARCH_PATHS = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    shutil.which("msedge") or ""
]

class PDFExportService:
    @classmethod
    def get_edge_path(cls) -> Optional[str]:
        for p in EDGE_SEARCH_PATHS:
            if p and os.path.exists(p) and os.path.isfile(p):
                return p
        return None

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
        Converts the canonical report HTML to high-fidelity PDF using headless Microsoft Edge.
        Ensures exact US Letter geometry and zero cost / zero external dependency.
        """
        edge_exe = cls.get_edge_path()
        if not edge_exe:
            raise RuntimeError(
                "Microsoft Edge executable not found. Headless PDF generation requires Microsoft Edge."
            )

        html_content = PreviewService.render_html(report_data)

        # Temporary files for HTML source, PDF output, and isolated headless Edge profile
        with tempfile.NamedTemporaryFile(suffix=".html", delete=False, mode="w", encoding="utf-8") as f_html:
            f_html.write(html_content)
            html_temp_path = f_html.name

        pdf_temp_path = html_temp_path.replace(".html", ".pdf")
        err_temp_path = html_temp_path.replace(".html", ".edge.err.log")
        edge_profile_dir = tempfile.mkdtemp(prefix="sonoaxis_edge_profile_")

        try:
            cmd = [
                edge_exe,
                "--headless",
                "--disable-gpu",
                "--no-first-run",
                "--no-default-browser-check",
                "--noerrdialogs",
                "--disable-background-networking",
                "--disable-extensions",
                "--disable-sync",
                "--no-pdf-header-footer",
                f"--user-data-dir={edge_profile_dir}",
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
                logger.error(f"Edge headless PDF conversion failed (code {returncode}): {err_msg}")
                raise RuntimeError(f"Edge PDF generation failed with exit code {returncode}")

            if not os.path.exists(pdf_temp_path) or os.path.getsize(pdf_temp_path) == 0:
                raise RuntimeError("Edge produced empty or missing PDF output.")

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
            if os.path.exists(edge_profile_dir):
                try:
                    shutil.rmtree(edge_profile_dir, ignore_errors=True)
                except Exception:
                    pass
