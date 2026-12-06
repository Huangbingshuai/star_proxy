from datetime import datetime, timedelta, timezone

from app.database import Database
from app.model_rate_limit import RateMonitor


def test_monitor_flush_and_read_separates_upstream_and_local(tmp_path):
    db = Database(tmp_path / 'db.sqlite')
    db.initialize()
    monitor = RateMonitor(db)
    monitor.record('project', 'key', 'model', 'inference', 'allowed')
    monitor.record('project', 'key', 'model', 'inference', 'local_rejected')
    monitor.record('project', 'key', 'model', 'inference', 'upstream_rejected')
    monitor.flush()
    result = monitor.query(project='project', key='key', model='model')
    assert sum(row['allowed'] for row in result['points']) == 1
    assert sum(row['localRejected'] for row in result['points']) == 1
    assert sum(row['upstreamRejected'] for row in result['points']) == 1
    assert result['complete'] is True


def test_monitor_overflow_is_visible_and_never_blocks(tmp_path):
    db = Database(tmp_path / 'db.sqlite')
    db.initialize()
    monitor = RateMonitor(db, max_pending=1)
    monitor.record('p', 'k', 'm', 'query', 'allowed')
    monitor.record('p', 'other', 'm', 'query', 'allowed')
    assert monitor.query()['complete'] is False


def test_monitor_cleans_old_rows_even_when_no_new_metrics_arrive(tmp_path):
    db = Database(tmp_path / 'db.sqlite')
    db.initialize()
    now = [datetime(2026, 12, 3, tzinfo=timezone.utc).timestamp()]
    old_minute = (datetime.fromtimestamp(now[0], timezone.utc) - timedelta(days=31)).replace(second=0, microsecond=0).isoformat()
    with db.connect() as connection:
        connection.execute(
            'INSERT INTO model_rate_metrics(minute,project_name,api_key_id,model_alias,operation,allowed) '
            'VALUES (?,?,?,?,?,?)', (old_minute, 'project', 'key', 'model', 'inference', 1),
        )
    monitor = RateMonitor(db, clock=lambda: now[0])
    monitor.flush()
    with db.connect() as connection:
        assert connection.execute('SELECT COUNT(*) FROM model_rate_metrics').fetchone()[0] == 0
