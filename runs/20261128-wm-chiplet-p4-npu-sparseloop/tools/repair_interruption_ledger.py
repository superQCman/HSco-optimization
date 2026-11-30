"""Align the missing-resource CSV record with the ledger header."""
import csv
from shutil import copyfile

from common import RUN, RAW, read

def main():
    ledger=RUN/"cost_ledger.csv"
    column_count=9
    with ledger.open(newline="") as stream:
        rows=list(csv.reader(stream))
    assert len(rows[0])==column_count
    meta=read(RUN/"derived/L07_INTERRUPTION.json")
    errors=[row for row in rows if len(row)!=column_count]
    assert len(errors)==1 and errors[0][:3]==["P4",meta["job"],"143"]
    bad=errors[0]
    assert len(bad)==column_count-1 and bad[3:6]==["","",""]
    assert bad[-1].endswith("paper_exact_l07_parallel.log")
    corrected=bad[:6]+[""]+bad[6:]
    copyfile(ledger,RAW/"cost_ledger_before_missing_rss_repair.csv")
    full=ledger.with_suffix(".tmp")
    with full.open("x",newline="") as stream:
        csv.writer(stream).writerows(corrected if row==bad else row for row in rows)
    full.replace(ledger)
    print("Restored the blank L07 RSS field. Wall, CPU and memory remain unmeasured.")

if __name__=="__main__":
    main()

