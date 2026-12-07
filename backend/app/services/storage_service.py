import io
import os
from pathlib import Path
import shutil
import tempfile
import uuid

from app.core.config import get_settings


class StorageService:
    """Abstraction over uploaded dataset, model artifact, and report file storage."""

    def __init__(self, base_dir: Path | None = None) -> None:
        settings = get_settings()
        self.base_dir = (base_dir or settings.storage_path).resolve()
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def _resolve_key(self, storage_key: str) -> Path:
        candidate = (self.base_dir / storage_key).resolve()
        if not candidate.is_relative_to(self.base_dir):
            raise ValueError("Invalid storage key path.")
        return candidate

    def exists(self, storage_key: str) -> bool:
        return self._resolve_key(storage_key).exists()

    def get_existing_path(self, storage_key: str) -> Path:
        target = self._resolve_key(storage_key)
        if not target.exists():
            raise FileNotFoundError(f"Stored file not found for key: {storage_key}")
        return target

    def _write_path_atomically(
        self,
        target: Path,
        extension: str,
        writer_fn,
    ) -> None:
        ext = extension.lstrip(".").lower() or "tmp"
        target.parent.mkdir(parents=True, exist_ok=True)

        tmp_path: str | None = None
        try:
            with tempfile.NamedTemporaryFile(
                dir=target.parent, prefix=".tmp_", suffix=f".{ext}", delete=False
            ) as tmp_file:
                tmp_path = tmp_file.name
                writer_fn(tmp_file)
                tmp_file.flush()
                os.fsync(tmp_file.fileno())
            os.replace(tmp_path, target)
            tmp_path = None
        finally:
            if tmp_path is not None and os.path.exists(tmp_path):
                os.unlink(tmp_path)

    def _write_atomically(
        self,
        user_id: uuid.UUID,
        extension: str,
        category: str,
        writer_fn,
    ) -> str:
        ext = extension.lstrip(".").lower()
        key = f"{user_id}/{category}/{uuid.uuid4()}.{ext}"
        target = self._resolve_key(key)
        self._write_path_atomically(target, ext, writer_fn)
        return key

    def save_text_at_key(self, storage_key: str, writer_fn) -> str:
        """Atomically stream UTF-8 text into a deterministic storage key."""
        target = self._resolve_key(storage_key)
        ext = target.suffix.lstrip(".").lower() or "txt"

        def _binary_wrapper(fh) -> None:
            text_fh = io.TextIOWrapper(fh, encoding="utf-8", newline="")
            try:
                writer_fn(text_fh)
                text_fh.flush()
            finally:
                text_fh.detach()

        self._write_path_atomically(target, ext, _binary_wrapper)
        return storage_key

    def save_bytes(
        self,
        user_id: uuid.UUID,
        extension: str,
        content: bytes,
        category: str = "datasets",
    ) -> str:
        return self._write_atomically(
            user_id=user_id,
            extension=extension,
            category=category,
            writer_fn=lambda fh: fh.write(content),
        )

    def save_file(
        self,
        user_id: uuid.UUID,
        extension: str,
        src_path: Path,
        category: str = "datasets",
    ) -> str:
        """Atomically store a file from disk without buffering the full contents in memory."""

        def _copy_from_src(dst_fh) -> None:
            with Path(src_path).open("rb") as src_fh:
                shutil.copyfileobj(src_fh, dst_fh, length=65_536)

        return self._write_atomically(
            user_id=user_id,
            extension=extension,
            category=category,
            writer_fn=_copy_from_src,
        )

    def read_bytes(self, storage_key: str) -> bytes:
        target = self._resolve_key(storage_key)
        if not target.exists():
            raise FileNotFoundError(f"Stored file not found for key: {storage_key}")
        return target.read_bytes()

    def read_head_bytes(
        self, storage_key: str, max_lines: int = 11, max_bytes: int = 262_144
    ) -> bytes:
        """Read only the first N lines (capped at max_bytes) for fast CSV previews."""
        target = self._resolve_key(storage_key)
        if not target.exists():
            raise FileNotFoundError(f"Stored file not found for key: {storage_key}")
        chunks: list[bytes] = []
        total = 0
        with target.open("rb") as fh:
            for idx, line in enumerate(fh):
                if idx >= max_lines or total + len(line) > max_bytes:
                    break
                chunks.append(line)
                total += len(line)
        return b"".join(chunks)

    def delete_file(self, storage_key: str) -> None:
        target = self._resolve_key(storage_key)
        if target.exists():
            target.unlink()
