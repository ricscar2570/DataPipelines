import re
from pathlib import Path
import unittest


class Boundary(unittest.TestCase):
    def test_isolation(self):
        self.assertIn("final_project.py",Path("dags/.airflowignore").read_text().splitlines())
        self.assertEqual([p.name for p in Path("orchestration").glob("*.py")],["listening.py"])
        paths=list(Path("orchestration").glob("*.py"))+list(Path("warehouse").glob("*.py"))
        paths+=list(Path(".github/workflows").glob("*.y*ml"))
        for path in paths:
            self.assertNotRegex(path.read_text().lower(),r"boto3|s3://|aws-actions|terraform apply|id-token: write|sam deploy|aws redshift|redshift_conn_id")
        for path in Path("warehouse").glob("*.sql"):
            self.assertNotRegex(path.read_text().lower(),r"\b(drop|truncate)\s+table\b")
