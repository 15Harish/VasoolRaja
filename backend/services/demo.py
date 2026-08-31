"""Load safe demo document manifests without exposing evaluation answer keys."""
import re
from pathlib import Path
from models.domain import CaseState

DATASET_ROOT = Path(__file__).resolve().parents[2] / 'demo_data' / 'source' / 'data'
RECOVEROS_DATASET_ROOT = Path(__file__).resolve().parents[2] / 'demo_data' / 'source' / 'RecoverOS_Dataset' / 'cases'
ACTIVE_CASE_EXCLUSIONS = frozenset({'REC-2020'})
EVALUATOR_ONLY_NAMES = {'ground_truth.json'}
SUPPORTED_DEMO_SUFFIXES = {'.pdf', '.txt', '.csv', '.eml', '.json', '.png', '.jpg', '.jpeg'}
TEXT_SUFFIXES = {'.txt', '.eml', '.json', '.csv'}
EMAIL_PATTERN = re.compile(r"(?i)\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b")


def active_case_directories(root: Path = RECOVEROS_DATASET_ROOT) -> tuple[Path, ...]:
    """Return the explicit active demo/evaluation corpus in stable order."""
    return tuple(sorted(
        path for path in root.iterdir()
        if path.is_dir() and path.name not in ACTIVE_CASE_EXCLUSIONS
    ))


def _read_source_text(path: Path) -> str:
    """Read only already-supplied text-like documents; never evaluator labels."""
    if path.suffix.lower() not in TEXT_SUFFIXES or path.name.lower() in EVALUATOR_ONLY_NAMES:
        return ""
    return path.read_text(encoding="utf-8", errors="replace")


def _company_tokens(value: str) -> list[str]:
    ignored = {"ltd", "limited", "pvt", "private", "llp", "inc", "company", "co"}
    return [token for token in re.findall(r"[a-z0-9]+", value.casefold()) if len(token) >= 4 and token not in ignored]


def _find_customer(case_dir: Path) -> tuple[str, str | None, str | None]:
    """Resolve an organisation from supplied sources, prioritising invoice buyer fields."""
    paths = [path for path in case_dir.rglob("*") if path.is_file()]
    invoice_paths = sorted(path for path in paths if "invoice" in path.name.casefold())
    # If an invoice is image-only or otherwise unreadable, use the next
    # case-owned structured/text source (PO, contract, delivery record, or
    # communication) rather than inventing a dashboard label.
    fallback_paths = sorted(path for path in paths if path not in invoice_paths)
    buyer = ""
    for path in [*invoice_paths, *fallback_paths]:
        match = re.search(r"(?im)^\s*(?:buyer|customer)\s*:\s*([^\r\n]+)", _read_source_text(path))
        if match:
            buyer = match.group(1).strip()
            break

    if not buyer:
        return "Unknown Customer", None, None

    # Expose only a contact that can be tied to the buyer's organisation name in
    # supplied correspondence. It is an optional manual-action convenience, not
    # a permission to send anything.
    buyer_tokens = _company_tokens(buyer)
    email = None
    phone = None
    for path in sorted(paths):
        text = _read_source_text(path)
        for candidate in EMAIL_PATTERN.findall(text):
            compact = re.sub(r"[^a-z0-9]", "", candidate.casefold())
            if any(token in compact for token in buyer_tokens):
                email = candidate
                break
        phone_match = re.search(r"(?im)^\s*(?:phone|mobile|contact)\s*:\s*([+0-9][0-9() .-]{6,})", text)
        if phone_match and not phone:
            phone = phone_match.group(1).strip()
        if email and phone:
            break
    return buyer, email, phone


def _safe_document_manifest(case_dir: Path, corpus: str) -> list[dict]:
    documents: list[dict] = []
    for source in sorted(
        path for path in case_dir.rglob('*')
        if path.is_file() and path.suffix.lower() in SUPPORTED_DEMO_SUFFIXES
    ):
        if source.name.lower() in EVALUATOR_ONLY_NAMES:
            continue
        documents.append({
            'id': f"{case_dir.name}-{source.relative_to(case_dir).as_posix()}",
            'name': source.name,
            'size': source.stat().st_size,
            'metadata': {
                'source': 'supplied_dataset',
                'corpus': corpus,
                'relative_path': source.relative_to(case_dir).as_posix(),
            },
        })
    return documents

def make_demo_cases() -> list[CaseState]:
    """Create safe case manifests from raw supplied files only.

    The label-bearing master CSV and every ground_truth.json file are evaluator
    inputs and are intentionally never read on this production-facing path.
    """
    states: list[CaseState] = []
    for case_dir in active_case_directories():
        customer, customer_email, customer_phone = _find_customer(case_dir)
        states.append(CaseState(
            case_id=case_dir.name,
            customer=customer,
            customer_email=customer_email,
            customer_phone=customer_phone,
            documents=_safe_document_manifest(case_dir, 'recoveros'),
        ))
    return states
