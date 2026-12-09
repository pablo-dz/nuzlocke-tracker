"""Regression coverage for compact SQLite persistence and schema migration."""
import io
import json
import socket
import sqlite3
import tempfile
import unittest
from contextlib import redirect_stdout
from copy import copy
from pathlib import Path
from unittest.mock import patch

from apps.tracker.inventory_events import InventoryEventDetector
from apps.tracker.main import handle_inventory_connection, main
from apps.tracker.storage import TrackerStorage, SCHEMA, SCHEMA_VERSION, encode


STATS = ('hp', 'attack', 'defense', 'speed', 'sp_attack', 'sp_defense')
ID = '00000064:00000001'


def mon(pid=1, slot=1, box=None, **changes):
    p = dict(pid=pid, ot_id=100, species=280, slot=slot,
             moves=[10, 45, 116, 0], pp=[35, 40, 30, 0], nature='Gentle',
             experience=345, friendship=90, ability_slot=1, held_item=0,
             ivs=dict.fromkeys(STATS, 31), evs=dict.fromkeys(STATS, 0),
             met_location=16, met_level=5, is_egg=False)
    if box is None:
        p.update(level=8, hp=25, max_hp=27, status=0, attack=15,
                 defense=10, speed=13, sp_attack=16, sp_defense=14)
    else:
        p['box'] = box
    p.update(changes)
    return p


def snapshot(seq, party=(), storage=()):
    return dict(schema_version=2, type='inventory_snapshot', game_code='BPEE',
                sequence=seq, party=list(party), storage=list(storage))


class InventoryStorageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / 'tracker.sqlite3'
        self.db = TrackerStorage(self.path, 'run', 'BPEE')
        self.addCleanup(self.db.close)
        self.session = self.db.start_session()
        self.detector = InventoryEventDetector()

    def record(self, seq, party=(), storage=()):
        m = snapshot(seq, party, storage)
        candidate = copy(self.detector)
        events = candidate.observe(m)
        saved = self.db.record(self.session, m, events)
        self.detector = candidate
        return saved

    def rows(self):
        return self.db.get_inventory()

    def event_types(self):
        return [r[0] for r in self.db.db.execute('SELECT type FROM events ORDER BY id')]

    def test_projection_and_compact_checkpoint(self):
        self.record(1, [mon()], [mon(pid=2, box=1)])
        party = self.db.get_checkpoint()['party'][0]
        self.assertEqual(party['hp'], 25)
        self.assertEqual(party['moves'], [10,45,116,0])
        self.assertEqual(party['friendship'], 90)
        self.assertEqual(party['ivs'], dict.fromkeys(STATS,31))
        self.assertNotIn('pp', party)
        self.assertNotIn('attack', party)
        raw = json.loads(self.db.db.execute('SELECT current_data FROM pokemon WHERE pokemon_id=?', (ID,)).fetchone()[0])
        self.assertFalse(set(raw) & {'pid','ot_id','species','slot','box','pp','attack'})
        checkpoint = json.loads(self.db.db.execute('SELECT payload FROM checkpoints').fetchone()[0])
        self.assertEqual(set(checkpoint), {'schema_version','type','game_code','sequence'})
        self.assertEqual(len(self.rows()), 2)

    def test_no_pokemon_rewrite_for_pp_only(self):
        self.record(1, [mon()], [mon(pid=2, box=1)])
        before = self.db.db.total_changes
        self.record(2, [mon(pp=[34,40,30,0])], [mon(pid=2, box=1)])
        self.assertEqual(self.db.db.total_changes-before, 1) # checkpoint only
        before = self.db.db.total_changes
        self.record(3, [mon(hp=24)], [mon(pid=2, box=1)])
        self.assertEqual(self.db.db.total_changes-before, 2) # one Pokemon + checkpoint
        self.assertEqual(self.event_types(), ['INVENTORY_INITIALIZED'])

    def test_location_unknown_and_return(self):
        self.record(1, storage=[mon(box=1)])
        self.record(2)
        entry = self.rows()[0]
        self.assertEqual(entry['location'], {'type':'unknown'})
        self.assertEqual(entry['last_known_location'], {'type':'box','box':1,'slot':1})
        self.assertEqual(self.db.get_checkpoint()['storage'], [])
        self.record(3, storage=[mon(box=14, slot=30)])
        self.assertEqual(len(self.rows()),1)
        self.assertEqual(self.rows()[0]['location'], {'type':'box','box':14,'slot':30})
        self.assertEqual(self.event_types(), ['INVENTORY_INITIALIZED'])
        self.record(4, [mon()])
        self.assertEqual(self.event_types()[-1], 'POKEMON_LOCATION_CHANGED')

    def test_faint_revival_and_box_projection(self):
        self.record(1, [mon()])
        self.record(2, [mon(hp=0)])
        self.record(3, [mon(hp=27)])
        self.record(4, storage=[mon(box=1)])
        self.assertEqual(self.event_types(), ['INVENTORY_INITIALIZED','POKEMON_FAINTED',
                                             'POKEMON_REVIVED','POKEMON_LOCATION_CHANGED'])
        self.assertFalse(set(self.rows()[0]['pokemon']) & {'hp','level','status','max_hp'})

    def test_reopen_historical_identities(self):
        self.record(1, [mon()], [mon(pid=2, box=1)])
        self.record(2, [mon()])
        self.db.end_session(self.session)
        other = TrackerStorage(self.path,'run','BPEE')
        try:
            session = other.start_session()
            detector = InventoryEventDetector(other.get_known_locations())
            first = snapshot(1, [mon(hp=0)])
            events = detector.observe(first)
            self.assertEqual([e['type'] for e in events], ['INVENTORY_INITIALIZED'])
            other.record(session, first, events)
            second = snapshot(2, [mon(hp=0)], [mon(pid=2, box=3)])
            events = detector.observe(second)
            self.assertEqual([e['type'] for e in events], ['POKEMON_OBSERVED_AGAIN','POKEMON_LOCATION_CHANGED'])
            other.record(session, second, events)
            self.assertEqual(len(other.get_inventory()),2)
        finally:
            other.close()

    def test_atomic_failure_and_candidate_independence(self):
        self.record(1, [mon()])
        message = snapshot(2, [mon(hp=0)], [mon(pid=2, box=1)])
        candidate = copy(self.detector)
        events = candidate.observe(message)
        self.assertEqual(len(self.detector.known),1)
        events.append({'type':'POKEMON_FAINTED','sequence':99,'data':{}})
        with self.assertRaises(ValueError):
            self.db.record(self.session,message,events)
        self.assertEqual(self.db.get_checkpoint()['sequence'],1)
        self.assertEqual(len(self.rows()),1)
        self.assertEqual(self.rows()[0]['pokemon']['hp'],25)
        self.assertEqual(self.event_types(),['INVENTORY_INITIALIZED'])
        self.assertEqual(self.detector.last_sequence,1)

    def test_protocol_v1_does_not_claim_box_is_current(self):
        self.record(1,storage=[mon(box=1)])
        self.db.end_session(self.session)
        session = self.db.start_session()
        self.db.record(session,dict(schema_version=1,type='party_snapshot',game_code='BPEE',sequence=1,party=[]),[])
        self.assertEqual(self.rows()[0]['location'],{'type':'unknown'})
        self.assertEqual(self.rows()[0]['last_known_location'],{'type':'box','box':1,'slot':1})
        self.assertNotIn('storage',self.db.get_checkpoint())

    def test_restart_supersedes_abandoned_session(self):
        self.record(1, [mon()])
        other = TrackerStorage(self.path,'run','BPEE')
        try:
            session = other.start_session()
            other.record(session,snapshot(1,[mon(hp=21)]),[])
            with self.assertRaises(ValueError):
                self.db.record(self.session,snapshot(2,[mon(hp=5)]),[])
            self.assertEqual(other.get_checkpoint()['party'][0]['hp'],21)
        finally:
            other.close()

    def test_invalid_optional_attributes_rejected(self):
        self.record(1,[mon()])
        with self.assertRaises(ValueError):
            self.record(2,[mon(ivs={'hp':99})])
        self.assertEqual(self.db.get_checkpoint()['sequence'],1)
        self.assertEqual(self.detector.last_sequence,1)

    def test_full_pc_constant_rows(self):
        records = [mon(pid=b*30+s,box=b+1,slot=s+1) for b in range(14) for s in range(30)]
        self.record(1,storage=records)
        before = self.db.db.total_changes
        self.record(2,storage=records)
        self.assertEqual(self.db.db.total_changes-before,1)
        self.assertEqual(len(self.rows()),420)
        self.assertEqual(len(self.db.get_checkpoint()['storage']),420)
        self.assertEqual(self.db.db.execute('SELECT COUNT(*) FROM checkpoints').fetchone()[0],1)

    def test_persistent_receiver(self):
        sender, receiver = socket.socketpair()
        with sender, receiver, redirect_stdout(io.StringIO()) as out:
            sender.sendall(b''.join((json.dumps(m)+'\n').encode() for m in
                                    (snapshot(1,[mon()]),snapshot(2,[mon(hp=0)]))))
            sender.shutdown(socket.SHUT_WR)
            handle_inventory_connection(receiver,self.db)
        self.assertIn('Persisted:',out.getvalue())
        self.assertIn('Accepted: 2',out.getvalue())
        self.assertEqual(self.event_types(),['INVENTORY_INITIALIZED','POKEMON_FAINTED'])

    def test_cli_run_enables_persistence(self):
        with patch('sys.argv',['main.py','--mode','inventory','--run','test']), \
             patch('apps.tracker.main.serve') as serve, \
             patch('apps.tracker.main.DATABASE_PATH',self.path), redirect_stdout(io.StringIO()):
            main()
        self.assertEqual(serve.call_args.args[0],8766)
        self.assertEqual(self.db.db.execute("SELECT count(*) FROM runs WHERE id='test'").fetchone()[0],1)


class MigrationTests(unittest.TestCase):
    def test_migrate_existing_runs_and_events_idempotently(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/'old.sqlite3'
            with sqlite3.connect(path) as db:
                db.executescript(SCHEMA) # original table definitions
                for run in ('old','another'):
                    db.execute('INSERT INTO runs VALUES (?,?,?)',(run,'BPEE','first'))
                    db.execute('INSERT INTO sessions VALUES (?,?,?,?)',(run,run,'first','end'))
                    for pid, active in ((1,1),(2,0)):
                        p = mon(pid=pid)
                        identity = f'{100:08X}:{pid:08X}'
                        db.execute('INSERT INTO pokemon VALUES (?,?,?,?,?,?,?)',
                                   (run,identity,p['species'],active,encode(p),'first','last'))
                    v1 = dict(schema_version=1,type='party_snapshot',game_code='BPEE',sequence=7,party=[mon()])
                    db.execute('INSERT INTO checkpoints VALUES (?,?,?,?,?)',(run,run,7,'last',encode(v1)))
                    db.execute('INSERT INTO events(session_id,sequence,event_index,type,pokemon_id,occurred_at,payload) VALUES (?,?,?,?,?,?,?)',
                               (run,7,0,'POKEMON_FAINTED',ID,'last','{"original":true}'))
            for _ in range(2):
                store = TrackerStorage(path,'old','BPEE')
                try:
                    self.assertEqual(store.db.execute('PRAGMA user_version').fetchone()[0],SCHEMA_VERSION)
                    self.assertEqual(store.db.execute('SELECT COUNT(*) FROM pokemon').fetchone()[0],4)
                    self.assertEqual(store.db.execute('SELECT payload FROM events').fetchall(),[('{"original":true}',)]*2)
                    self.assertEqual([p['location']['type'] for p in store.get_inventory()],['party','unknown'])
                    self.assertEqual(store.get_checkpoint()['sequence'],7)
                    self.assertNotIn('pp',store.get_checkpoint()['party'][0])
                finally:
                    store.close()

    def test_failed_migration_rolls_back_schema(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/'bad.sqlite3'
            with sqlite3.connect(path) as db:
                db.executescript(SCHEMA)
                db.execute('INSERT INTO runs VALUES (?,?,?)',('run','BPEE','first'))
                db.execute('INSERT INTO pokemon VALUES (?,?,?,?,?,?,?)',('run',ID,280,1,'{}','first','last'))
            with self.assertRaises(KeyError):
                TrackerStorage(path,'run','BPEE')
            with sqlite3.connect(path) as db:
                self.assertEqual(db.execute('PRAGMA user_version').fetchone()[0],0)
                self.assertNotIn('location_type',[r[1] for r in db.execute('PRAGMA table_info(pokemon)')])
                self.assertEqual(db.execute('SELECT current_data FROM pokemon').fetchone()[0],'{}')


if __name__ == '__main__':
    unittest.main()
