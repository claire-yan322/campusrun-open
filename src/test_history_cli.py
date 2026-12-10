"""Offline regressions for current and legacy history response formats."""
import importlib.util
import io
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch
from history.models import parse_history_records, history_record_status

class HistoryCliTests(unittest.TestCase):
    def test_list_and_legacy_envelope(self):
        rows=[{'rrid':1,'totalDis':2150,'totalTime':760,'status':1,'complete':True}]
        for data in (rows,{'recordList':rows},json.dumps(rows),json.dumps({'recordList':rows})):
            self.assertEqual(parse_history_records(data),rows)
        for data in (None,[],{'recordList':None},{'recordList':[]}):
            self.assertEqual(parse_history_records(data),[])

    def test_malformed_response_is_not_silently_empty(self):
        for data in ({},1,{'recordList':{}},['invalid'],'{broken'):
            with self.assertRaises(ValueError):parse_history_records(data)

    def test_normal_status_does_not_override_incomplete_flag(self):
        # status=0 才是达标，1 是「数据异常」（真实 App 提交的记录恒为 0）
        self.assertEqual(history_record_status({'status':0,'complete':True}),'达标')
        self.assertEqual(history_record_status({'status':1,'complete':True}),'未达标(数据异常)')
        self.assertEqual(history_record_status({'status':1,'complete':False}),'未达标')
        self.assertNotEqual(history_record_status({'status':1}),'达标')

if __name__=='__main__':unittest.main()
