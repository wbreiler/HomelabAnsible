from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'files/hermes-relay'))
import media_trace as media


class MediaTrace(unittest.TestCase):
    def test_matches_the_request_and_reports_import_problem(self):
        values=[{'type':'movie','status':2,'media':{'externalServiceId':10,'tmdbId':123}}, {'tmdbId':123},
                [{'status':'completed','trackedDownloadStatus':'warning','downloadId':'id','downloadClient':'sab',
                  'statusMessages':[{'messages':['folder does not exist'] }]}]]
        with patch.object(media,'get',side_effect=values), patch.object(media,'client_state',return_value='SABnzbd: Completed.'):
            out=media.trace({},7)
        self.assertIn('path inaccessible',out)
        self.assertIn('Completed',out)

    def test_mismatched_library_record_never_reads_queue_or_downloader(self):
        values=[{'type':'movie','status':2,'media':{'externalServiceId':10,'tmdbId':123}}, {'tmdbId':987}]
        with patch.object(media,'get',side_effect=values) as get:
            self.assertIn('identifier differs',media.trace({},7))
            self.assertEqual(get.call_count,2)
