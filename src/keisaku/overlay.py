"""The live hot-layer overlay: one function every reader calls.

The hot layer has one home, the state-summary block. The state file carries
none of it, so every face derives it at read time from the live parse and
passes its records through `overlay_live`.

What the overlay sets is the hot layer and what is cut from it: `state`, the
derived `headline` (unless one was authored), and the closeout contract's
flags. Everything downstream (`blocked`, staleness, age, the last layer,
`in_production`'s stage) is computed from `state` after it, at read.
"""

from datetime import datetime

from keisaku.headline import derive_headline
from keisaku.ingest.closeout import ContractParse, is_closeout_issue
from keisaku.models import SPEC_VERSION, KeisakuProvenance, WorkRecord


def overlay_live(record: WorkRecord, parse: ContractParse) -> WorkRecord:
    """Hot over cold, in place: the live block replaces `state`; the headline
    is derived from the live NEXT unless the record carries an authored one;
    the live closeout flags replace any on the record, and other contracts'
    flags (the description contract's) ride along from the record.

    The derivation records no headline default and the state file holds no
    derived headline, so a headline present on a record read from the file is
    authored.
    """
    record.state = parse.block
    if record.headline is None:
        record.headline = derive_headline(parse.block.next if parse.block else None)
    if record.provenance is None:
        record.provenance = KeisakuProvenance(
            generated_at=datetime.now().isoformat(timespec="seconds"),
            generator_version=str(SPEC_VERSION),
        )
    carried = [i for i in record.provenance.contract_issues if not is_closeout_issue(i)]
    record.provenance.contract_issues = [*parse.issues, *carried]
    return record
