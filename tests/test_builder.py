import logging
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import builder


@unittest.skipUnless(builder.HAS_POLARS and builder.HAS_DUCKDB, 'polars and duckdb are not installed')
class ExportParquetTest(unittest.TestCase):
    def test_optional_field_that_first_appears_late(self):
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)
        rows = [{'id': str(i)} for i in range(500)] + [{'id': 'last', 'reason_url': 'https://example.org'}]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'records.parquet'
            builder.export_parquet(rows, path)
            result = builder.duckdb.sql(
                f"SELECT count(*), count(reason_url), max(reason_url) FROM read_parquet('{path}')"
            ).fetchall()[0]
        self.assertEqual(result, (501, 1, 'https://example.org'))


if __name__ == '__main__':
    unittest.main()
