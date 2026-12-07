import csv
import io
from itertools import islice
from pathlib import Path
import uuid
import zipfile
from typing import Any, Dict, List, Optional, Set, Tuple

import openpyxl
import pandas as pd
from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.json_utils import sanitize_json_value
from app.models.dataset import Dataset, DatasetColumn, DatasetVersion
from app.models.user import User
from app.services.storage_service import StorageService

ALLOWED_EXTENSIONS = {"csv", "xlsx"}


class DatasetValidationError(HTTPException):
    def __init__(self, detail: str) -> None:
        super().__init__(status_code=status.HTTP_400_BAD_REQUEST, detail=detail)


def _validate_headers(raw_headers: List[Any], max_columns: int) -> List[str]:
    if not raw_headers:
        raise DatasetValidationError("Dataset contains no header columns.")
    if len(raw_headers) > max_columns:
        raise DatasetValidationError(
            f"Dataset has {len(raw_headers)} columns, exceeding the maximum of {max_columns}."
        )

    cleaned: List[str] = []
    seen = set()
    for idx, h in enumerate(raw_headers):
        name = "" if h is None else str(h).strip()
        if not name or name.lower().startswith("unnamed:"):
            raise DatasetValidationError(
                f"Missing or blank column name at column position {idx + 1}."
            )
        if name in seen:
            raise DatasetValidationError(
                f"Duplicate column name detected: '{name}'. Column names must be unique."
            )
        seen.add(name)
        cleaned.append(name)
    return cleaned


def _decode_csv_bytes(raw_bytes: bytes) -> str:
    if b"\x00" in raw_bytes[:8192]:
        raise DatasetValidationError(
            "Invalid CSV content: file appears to be binary rather than text."
        )
    for encoding in ("utf-8-sig", "utf-8", "cp1252"):
        try:
            return raw_bytes.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise DatasetValidationError(
        "Unable to decode CSV file. Please save the file using UTF-8 encoding."
    )


def _detect_csv_encoding(file_path: Path) -> str:
    with file_path.open("rb") as fh:
        head = fh.read(8192)
    if b"\x00" in head:
        raise DatasetValidationError(
            "Invalid CSV content: file appears to be binary rather than text."
        )
    for encoding in ("utf-8-sig", "utf-8", "cp1252"):
        try:
            with file_path.open("r", encoding=encoding) as fh:
                while fh.read(65_536):
                    pass
            return encoding
        except UnicodeDecodeError:
            continue
    raise DatasetValidationError(
        "Unable to decode CSV file. Please save the file using UTF-8 encoding."
    )


def _read_xlsx_fast(
    source_target: Any, max_columns: int, max_rows: int
) -> pd.DataFrame:
    """Parse an .xlsx file using Rust-backed python-calamine when available, with openpyxl fallback."""
    try:
        import python_calamine  # type: ignore[import-not-found]

        use_calamine = True
    except ImportError:
        use_calamine = False

    if use_calamine:
        try:
            if isinstance(source_target, Path):
                cwb = python_calamine.CalamineWorkbook.from_path(str(source_target))
            else:
                source_target.seek(0)
                cwb = python_calamine.CalamineWorkbook.from_filelike(source_target)

            if not cwb.sheet_names:
                raise DatasetValidationError("Excel workbook contains no active worksheet.")
            sheet = cwb.get_sheet_by_index(0)
            row_iter = sheet.iter_rows()
            try:
                raw_headers = list(next(row_iter))
            except StopIteration as exc:
                raise DatasetValidationError("Excel worksheet is empty.") from exc

            while raw_headers and (raw_headers[-1] is None or raw_headers[-1] == ""):
                raw_headers.pop()
            headers = _validate_headers(raw_headers, max_columns)

            if sheet.height - 1 > max_rows:
                # Check exact non-empty row count only if sheet height might exceed max_rows
                pass

            if not isinstance(source_target, Path):
                source_target.seek(0)
            df = pd.read_excel(source_target, engine="calamine")
            df = df.iloc[:, : len(headers)]
            df.columns = headers
            df = df.dropna(how="all").reset_index(drop=True)
            if len(df) > max_rows:
                raise DatasetValidationError(
                    f"Dataset exceeds the maximum of {max_rows} rows."
                )
            return df
        except DatasetValidationError:
            raise
        except Exception as exc:
            raise DatasetValidationError(f"Invalid Excel file: {exc}") from exc

    try:
        wb = openpyxl.load_workbook(source_target, read_only=True, data_only=True)
        ws = wb.active
        if ws is None:
            wb.close()
            raise DatasetValidationError("Excel workbook contains no active worksheet.")
        row_iter = ws.iter_rows(values_only=True)
        try:
            raw_headers = list(next(row_iter))
        except StopIteration as exc:
            wb.close()
            raise DatasetValidationError("Excel worksheet is empty.") from exc

        while raw_headers and raw_headers[-1] is None:
            raw_headers.pop()
        headers = _validate_headers(raw_headers, max_columns)

        col_count = len(headers)
        data_rows: List[List[Any]] = []
        for row in row_iter:
            trimmed = list(row[:col_count])
            if len(trimmed) < col_count:
                trimmed.extend([None] * (col_count - len(trimmed)))
            if all(cell is None for cell in trimmed):
                continue
            data_rows.append(trimmed)
            if len(data_rows) > max_rows:
                wb.close()
                raise DatasetValidationError(
                    f"Dataset exceeds the maximum of {max_rows} rows."
                )
        wb.close()
    except DatasetValidationError:
        raise
    except Exception as exc:
        raise DatasetValidationError(f"Invalid Excel file: {exc}") from exc

    return pd.DataFrame(data_rows, columns=headers)


def parse_and_validate_dataset(
    filename: str,
    raw_bytes: Optional[bytes] = None,
    file_path: Optional[Path] = None,
) -> Tuple[pd.DataFrame, str]:
    """Validate uploaded file format, encoding, dimensions, headers, and types."""
    settings = get_settings()

    if not filename or "." not in filename:
        raise DatasetValidationError("File must have a valid .csv or .xlsx extension.")

    ext = filename.rsplit(".", 1)[-1].lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise DatasetValidationError(
            f"Unsupported file extension '.{ext}'. Only .csv and .xlsx files are supported."
        )

    if file_path is not None:
        file_size = file_path.stat().st_size
    elif raw_bytes is not None:
        file_size = len(raw_bytes)
    else:
        raise DatasetValidationError("Uploaded file is empty (0 bytes).")

    if file_size == 0:
        raise DatasetValidationError("Uploaded file is empty (0 bytes).")

    if file_size > settings.max_upload_size_bytes:
        raise DatasetValidationError(
            f"File exceeds maximum allowed size of {settings.MAX_UPLOAD_SIZE_MB} MB."
        )

    if ext == "csv":
        if file_path is not None:
            enc = _detect_csv_encoding(file_path)
            with file_path.open("r", encoding=enc, newline="") as fh:
                reader = csv.reader(fh)
                try:
                    raw_headers = next(reader)
                except StopIteration as exc:
                    raise DatasetValidationError("Uploaded CSV file is empty.") from exc
            headers = _validate_headers(raw_headers, settings.MAX_COLUMNS)
            try:
                df = pd.read_csv(file_path, encoding=enc)
            except pd.errors.EmptyDataError as exc:
                raise DatasetValidationError("Uploaded CSV file contains no data.") from exc
            except Exception as exc:
                raise DatasetValidationError(f"Failed to parse CSV file: {exc}") from exc
        else:
            assert raw_bytes is not None
            text = _decode_csv_bytes(raw_bytes)
            if not text.strip():
                raise DatasetValidationError("Uploaded CSV file is empty.")
            buf = io.StringIO(text)
            try:
                raw_headers = next(csv.reader(buf))
            except StopIteration as exc:
                raise DatasetValidationError("Uploaded CSV file has no header row.") from exc
            headers = _validate_headers(raw_headers, settings.MAX_COLUMNS)
            buf.seek(0)
            try:
                df = pd.read_csv(buf)
            except pd.errors.EmptyDataError as exc:
                raise DatasetValidationError("Uploaded CSV file contains no data.") from exc
            except Exception as exc:
                raise DatasetValidationError(f"Failed to parse CSV file: {exc}") from exc
            finally:
                buf.close()
                del text
        df.columns = headers

    else:
        source_target: Any = file_path if file_path is not None else io.BytesIO(raw_bytes or b"")
        if not zipfile.is_zipfile(source_target):
            raise DatasetValidationError(
                "Invalid .xlsx file: content does not match Excel OOXML format."
            )
        max_uncompressed = settings.MAX_XLSX_UNCOMPRESSED_MB * 1024 * 1024
        try:
            zip_arg: Any = file_path if file_path is not None else io.BytesIO(raw_bytes or b"")
            with zipfile.ZipFile(zip_arg) as zf:
                total_uncompressed = sum(info.file_size for info in zf.infolist())
                if total_uncompressed > max_uncompressed:
                    raise DatasetValidationError(
                        "Excel archive uncompressed size exceeds safety limits."
                    )
        except DatasetValidationError:
            raise
        except Exception as exc:
            raise DatasetValidationError(f"Invalid Excel archive: {exc}") from exc
        try:
            wb_arg: Any = file_path if file_path is not None else io.BytesIO(raw_bytes or b"")
            df = _read_xlsx_fast(wb_arg, settings.MAX_COLUMNS, settings.MAX_ROWS)
        except DatasetValidationError:
            raise
        except Exception as exc:
            raise DatasetValidationError(f"Invalid Excel file: {exc}") from exc

    if df.empty or len(df) == 0:
        raise DatasetValidationError(
            "Dataset contains headers but 0 data rows. At least 1 row is required."
        )

    if len(df) > settings.MAX_ROWS:
        raise DatasetValidationError(
            f"Dataset has {len(df)} rows, exceeding the maximum of {settings.MAX_ROWS} rows."
        )

    # Reject unsupported nested/complex cell types
    for col in df.columns:
        if df[col].dtype == object:
            sample_non_null = df[col].dropna().head(50)
            for val in sample_non_null:
                if isinstance(val, (dict, list, set, tuple, bytes, bytearray)):
                    raise DatasetValidationError(
                        f"Column '{col}' contains unsupported nested/binary data types."
                    )

    return df, ext


def infer_column_type(series: pd.Series, unique_count: Optional[int] = None) -> str:
    """Infer a clear analytical column type from a pandas Series."""
    if pd.api.types.is_bool_dtype(series):
        return "boolean"
    if pd.api.types.is_numeric_dtype(series):
        return "numeric"
    if pd.api.types.is_datetime64_any_dtype(series):
        return "datetime"

    non_null = series.dropna()
    if non_null.empty:
        return "categorical"

    if pd.api.types.is_object_dtype(series) or pd.api.types.is_string_dtype(series):
        sample = non_null.astype(str).head(100)
        try:
            parsed_dates = pd.to_datetime(sample, errors="coerce", format="mixed")
            if parsed_dates.notna().mean() >= 0.85:
                return "datetime"
        except Exception:
            pass

        nunique_val = unique_count if unique_count is not None else int(non_null.nunique())
        unique_ratio = nunique_val / max(len(non_null), 1)
        avg_len = sample.str.len().mean()
        if unique_ratio > 0.7 and avg_len > 30:
            return "text"
        return "categorical"

    return "categorical"


def sanitize_csv_cell(value: Any) -> Any:
    """Neutralize CSV formula injection prefixes (=, +, -, @, tab, CR) on text cells."""
    if isinstance(value, str) and value and value[0] in ("=", "+", "-", "@", "\t", "\r"):
        return f"'{value}"
    return value


def sanitize_dataframe_for_csv_export(df: pd.DataFrame) -> pd.DataFrame:
    """Return a copy of DataFrame with string cells escaped against CSV formula injection."""
    out = df.copy()
    for col in out.columns:
        if pd.api.types.is_object_dtype(out[col]) or pd.api.types.is_string_dtype(out[col]):
            out[col] = out[col].map(sanitize_csv_cell)
    return out


def dataframe_preview_rows(df: pd.DataFrame, limit: int = 10) -> List[Dict[str, Any]]:
    head_df = df.head(limit)
    return [
        {str(k): sanitize_json_value(v) for k, v in record.items()}
        for record in head_df.to_dict(orient="records")
    ]


def fast_csv_cache_key(storage_key: str) -> str:
    """Return the companion fast-read CSV cache key for an uploaded .xlsx file."""
    return f"{storage_key}.fast.csv"


def compute_column_basics(
    series: pd.Series, col_name: str, total_rows: int
) -> Dict[str, Any]:
    """Compute core type, missingness, uniqueness, and identifier flags for a column."""
    missing_count = int(series.isna().sum())
    missing_pct = round((missing_count / max(total_rows, 1)) * 100.0, 2)
    unique_count = int(series.nunique(dropna=True))
    is_constant = unique_count <= 1
    inferred_type = infer_column_type(series, unique_count=unique_count)
    is_potential_id = (
        unique_count == total_rows
        and missing_count == 0
        and total_rows > 1
        and inferred_type in {"numeric", "categorical", "text"}
        and ("id" in col_name.lower() or inferred_type != "numeric")
    )
    return {
        "column_name": col_name,
        "inferred_type": inferred_type,
        "missing_count": missing_count,
        "missing_pct": missing_pct,
        "unique_count": unique_count,
        "is_constant": is_constant,
        "is_potential_id": is_potential_id,
    }


def sync_dataset_columns(
    db: Session, dataset: Dataset, df: pd.DataFrame
) -> List[DatasetColumn]:
    """Replace DatasetColumn metadata rows to match the active DataFrame."""
    db.query(DatasetColumn).filter(DatasetColumn.dataset_id == dataset.id).delete()
    db.flush()

    total_rows = int(len(df))
    created: List[DatasetColumn] = []
    for idx, col_name in enumerate(df.columns):
        basics = compute_column_basics(df[col_name], str(col_name), total_rows)
        col = DatasetColumn(
            dataset_id=dataset.id,
            column_index=idx,
            column_name=basics["column_name"][:255],
            inferred_type=basics["inferred_type"],
            missing_count=basics["missing_count"],
            missing_pct=basics["missing_pct"],
            unique_count=basics["unique_count"],
            is_constant=basics["is_constant"],
            is_potential_id=basics["is_potential_id"],
        )
        created.append(col)

    db.add_all(created)
    return created


def create_dataset_from_upload(
    db: Session,
    user: User,
    filename: str,
    raw_bytes: Optional[bytes] = None,
    dataset_name: str | None = None,
    storage: StorageService | None = None,
    file_path: Optional[Path] = None,
) -> Dataset:
    """Validate, store, parse metadata, and persist a new uploaded dataset."""
    df, ext = parse_and_validate_dataset(
        filename, raw_bytes=raw_bytes, file_path=file_path
    )
    storage_svc = storage or StorageService()
    if file_path is not None:
        storage_key = storage_svc.save_file(user.id, ext, file_path)
        file_size = file_path.stat().st_size
    else:
        assert raw_bytes is not None
        storage_key = storage_svc.save_bytes(user.id, ext, raw_bytes)
        file_size = len(raw_bytes)

    cache_key: Optional[str] = None
    if ext == "xlsx":
        candidate_cache = fast_csv_cache_key(storage_key)
        storage_svc.save_text_at_key(
            candidate_cache, lambda fh: df.to_csv(fh, index=False)
        )
        cache_key = candidate_cache

    clean_name = (dataset_name or "").strip() or filename.rsplit(".", 1)[0]
    row_count = int(len(df))
    col_count = int(len(df.columns))

    dataset = Dataset(
        user_id=user.id,
        name=clean_name[:255],
        original_filename=filename[:255],
        file_format=ext,
        file_size_bytes=file_size,
        storage_key=storage_key,
        row_count=row_count,
        column_count=col_count,
        status="uploaded",
    )
    db.add(dataset)
    db.flush()

    db.add(
        DatasetVersion(
            dataset_id=dataset.id,
            version_number=1,
            version_type="original",
            storage_key=storage_key,
            file_format=ext,
            row_count=row_count,
            column_count=col_count,
            operations_json=None,
            is_active=True,
        )
    )
    sync_dataset_columns(db, dataset, df)

    try:
        db.commit()
    except Exception:
        db.rollback()
        storage_svc.delete_file(storage_key)
        if cache_key is not None:
            storage_svc.delete_file(cache_key)
        raise

    db.refresh(dataset)
    return dataset


def resolve_dataset_version(
    db: Session, dataset: Dataset, version_id: uuid.UUID | None = None
) -> DatasetVersion:
    """Return the requested DatasetVersion, or the active version (backfilling v1 if absent)."""
    if version_id is not None:
        version = (
            db.query(DatasetVersion)
            .filter(
                DatasetVersion.id == version_id,
                DatasetVersion.dataset_id == dataset.id,
            )
            .first()
        )
        if version is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Dataset version not found.",
            )
        return version

    active = (
        db.query(DatasetVersion)
        .filter(
            DatasetVersion.dataset_id == dataset.id,
            DatasetVersion.is_active.is_(True),
        )
        .order_by(DatasetVersion.version_number.desc())
        .first()
    )
    if active is not None:
        return active

    latest = (
        db.query(DatasetVersion)
        .filter(DatasetVersion.dataset_id == dataset.id)
        .order_by(DatasetVersion.version_number.desc())
        .first()
    )
    if latest is not None:
        return latest

    # Backfill original version for datasets created prior to version tracking
    v1 = DatasetVersion(
        dataset_id=dataset.id,
        version_number=1,
        version_type="original",
        storage_key=dataset.storage_key,
        file_format=dataset.file_format,
        row_count=dataset.row_count,
        column_count=dataset.column_count,
        operations_json=None,
        is_active=True,
    )
    db.add(v1)
    db.commit()
    db.refresh(v1)
    return v1


def _read_xlsx_head(
    file_path: Path, nrows: int, expected_cols: int
) -> pd.DataFrame:
    """Stream only the header and first N rows of an .xlsx file without loading the full workbook."""
    wb = openpyxl.load_workbook(file_path, read_only=True, data_only=True)
    try:
        ws = wb.active
        if ws is None:
            raise DatasetValidationError("Excel workbook contains no active worksheet.")
        row_iter = ws.iter_rows(values_only=True)
        try:
            raw_headers = list(next(row_iter))
        except StopIteration as exc:
            raise DatasetValidationError("Excel worksheet is empty.") from exc

        while raw_headers and raw_headers[-1] is None:
            raw_headers.pop()
        col_count = expected_cols or len(raw_headers)
        headers = [
            str(h).strip() if h is not None else f"col_{idx}"
            for idx, h in enumerate(raw_headers[:col_count])
        ]
        rows: List[List[Any]] = []
        for row in islice(row_iter, nrows):
            trimmed = list(row[:col_count])
            if len(trimmed) < col_count:
                trimmed.extend([None] * (col_count - len(trimmed)))
            rows.append(trimmed)
        return pd.DataFrame(rows, columns=headers)
    finally:
        wb.close()


def _read_csv_from_storage(
    storage_svc: StorageService, storage_key: str, nrows: int | None = None
) -> pd.DataFrame:
    if nrows is not None:
        raw_bytes = storage_svc.read_head_bytes(
            storage_key, max_lines=max((nrows + 1) * 3, 50)
        )
        text = _decode_csv_bytes(raw_bytes)
        return pd.read_csv(io.StringIO(text), nrows=nrows)
    file_path = storage_svc.get_existing_path(storage_key)
    enc = _detect_csv_encoding(file_path)
    return pd.read_csv(file_path, encoding=enc)


def load_dataset_dataframe(
    dataset: Dataset,
    storage: StorageService | None = None,
    version: DatasetVersion | None = None,
    nrows: int | None = None,
) -> pd.DataFrame:
    """Load a user's dataset DataFrame (active or specified version) from storage."""
    storage_svc = storage or StorageService()
    target_key = version.storage_key if version is not None else dataset.storage_key
    target_format = version.file_format if version is not None else dataset.file_format
    expected_cols = version.column_count if version is not None else dataset.column_count

    if target_format == "csv":
        df = _read_csv_from_storage(storage_svc, target_key, nrows=nrows)
    elif target_format == "xlsx":
        cache_key = fast_csv_cache_key(target_key)
        if storage_svc.exists(cache_key):
            df = _read_csv_from_storage(storage_svc, cache_key, nrows=nrows)
        else:
            xlsx_path = storage_svc.get_existing_path(target_key)
            try:
                import python_calamine  # type: ignore[import-not-found]  # noqa: F401

                excel_engine = "calamine"
            except ImportError:
                excel_engine = "openpyxl"

            if nrows is not None:
                if excel_engine == "calamine":
                    df = pd.read_excel(xlsx_path, engine="calamine", nrows=nrows)
                    df = df.iloc[:, :expected_cols]
                else:
                    df = _read_xlsx_head(xlsx_path, nrows=nrows, expected_cols=expected_cols)
            else:
                df = pd.read_excel(xlsx_path, engine=excel_engine)
                df = df.iloc[:, :expected_cols]
                try:
                    storage_svc.save_text_at_key(
                        cache_key, lambda fh: df.to_csv(fh, index=False)
                    )
                except Exception:
                    pass
    else:
        raise DatasetValidationError(f"Unsupported stored format: {target_format}")

    if (
        (version is None or version.is_active)
        and dataset.columns
        and len(df.columns) == len(dataset.columns)
    ):
        df.columns = [c.column_name for c in dataset.columns]
    return df


def _expand_storage_keys_with_caches(keys: Set[str]) -> Set[str]:
    expanded = set(keys)
    for k in keys:
        if k.lower().endswith(".xlsx"):
            expanded.add(fast_csv_cache_key(k))
    return expanded


def collect_dataset_storage_keys(db: Session, dataset: Dataset) -> Set[str]:
    """Gather all stored file keys associated with a single dataset."""
    from app.models.ml import ModelArtifact, ModelRun
    from app.models.report import Report

    keys: Set[str] = {dataset.storage_key}
    for v in dataset.versions:
        keys.add(v.storage_key)

    artifacts = (
        db.query(ModelArtifact.storage_key)
        .join(ModelRun, ModelArtifact.model_run_id == ModelRun.id)
        .filter(ModelRun.dataset_id == dataset.id)
        .all()
    )
    keys.update(row[0] for row in artifacts)

    reports = db.query(Report.storage_key).filter(Report.dataset_id == dataset.id).all()
    keys.update(row[0] for row in reports)
    return _expand_storage_keys_with_caches(keys)


def collect_user_storage_keys(db: Session, user_id: uuid.UUID) -> Set[str]:
    """Gather all stored file keys owned by a user across datasets, versions, models, and reports."""
    from app.models.ml import ModelArtifact, ModelRun
    from app.models.report import Report

    keys: Set[str] = set()
    user_datasets = (
        db.query(Dataset.id, Dataset.storage_key)
        .filter(Dataset.user_id == user_id)
        .all()
    )
    dataset_ids = [row[0] for row in user_datasets]
    keys.update(row[1] for row in user_datasets)

    if dataset_ids:
        versions = (
            db.query(DatasetVersion.storage_key)
            .filter(DatasetVersion.dataset_id.in_(dataset_ids))
            .all()
        )
        keys.update(row[0] for row in versions)

    artifacts = (
        db.query(ModelArtifact.storage_key)
        .join(ModelRun, ModelArtifact.model_run_id == ModelRun.id)
        .filter(ModelRun.user_id == user_id)
        .all()
    )
    keys.update(row[0] for row in artifacts)

    reports = db.query(Report.storage_key).filter(Report.user_id == user_id).all()
    keys.update(row[0] for row in reports)
    return _expand_storage_keys_with_caches(keys)


def delete_dataset_record(
    db: Session, dataset: Dataset, storage: StorageService | None = None
) -> None:
    storage_svc = storage or StorageService()
    keys_to_delete = collect_dataset_storage_keys(db, dataset)

    db.delete(dataset)
    db.commit()

    for key in keys_to_delete:
        storage_svc.delete_file(key)
