import asyncio
import json
import sqlite3
import time
from decimal import Decimal

import pytest
import pyotp

from app.database import Database, _migrate_sales_rate_snapshots
from app.billing import BillingManager, current_month
from test_billing import SUPER_ACTOR
from conftest import create_project
from test_provider_relay import provision, relay_client


def test_sales_snapshot_conflicts_zero_price_and_repeat_initialization(tmp_path):
    db = Database(tmp_path / 'sales.db')
    db.initialize()
    with db.connect() as connection:
        connection.execute("INSERT INTO projects(name,display_name) VALUES ('legacy-project','Legacy')")
        connection.execute("INSERT INTO billing_statements(id,statement_number,project_name,billing_month,status,total_micros) VALUES ('legacy-bill','B-1','legacy-project','2026-01','confirmed',123456)")
        for alias in ('migration-single', 'migration-conflict', 'migration-reference'):
            connection.execute("INSERT INTO model_catalog(alias,display_name,provider,modality,protocol,upstream_model) VALUES (?,?,'openai','text','openai_text',?)", (alias, alias, alias))
        for row in (
            ('r1', 'migration-single', '', 0, 'admin'),
            ('r2', 'migration-conflict', '', 100, 'admin:provider'),
            ('r3', 'migration-conflict', 'modeltop:text', 200, 'admin:modeltop'),
            ('r4', 'migration-reference', '', 300, 'system:volcengine:test'),
            ('r5', 'migration-reference', 'modeltop:text', 400, 'system:modeltop:test'),
        ):
            connection.execute("INSERT INTO billing_model_rates(id,model_alias,metric,resolution,effective_month,unit_size,unit_price_micros,created_by) VALUES (?,?,'input_tokens',?,'2026-01',1000000,?,?)", row)
        connection.execute("DELETE FROM billing_sales_rates")
        connection.execute("DELETE FROM billing_reference_rates")
        connection.execute("DELETE FROM billing_sales_migration_conflicts")
        connection.execute("DELETE FROM app_migrations WHERE id='model-sales-rate-snapshots-v1'")
        _migrate_sales_rate_snapshots(connection)
    db.initialize()
    db.initialize()
    with db.connect() as connection:
        assert connection.execute("SELECT unit_price_micros FROM billing_sales_rates WHERE model_alias='migration-single'").fetchone()[0] == 0
        assert connection.execute("SELECT COUNT(*) FROM billing_sales_rates WHERE model_alias='migration-conflict'").fetchone()[0] == 0
        conflict = connection.execute("SELECT status,candidates_json FROM billing_sales_migration_conflicts WHERE model_alias='migration-conflict'").fetchone()
        assert conflict['status'] == 'pending' and len(json.loads(conflict['candidates_json'])) == 2
        assert connection.execute("SELECT COUNT(*) FROM billing_reference_rates WHERE model_alias='migration-conflict'").fetchone()[0] == 0
        assert connection.execute("SELECT COUNT(*) FROM billing_sales_rates WHERE model_alias='migration-reference'").fetchone()[0] == 0
        assert connection.execute("SELECT COUNT(*) FROM billing_sales_migration_conflicts WHERE model_alias='migration-reference'").fetchone()[0] == 0
        assert connection.execute("SELECT COUNT(*) FROM billing_reference_rates WHERE model_alias='migration-reference'").fetchone()[0] == 2
        assert connection.execute("SELECT COUNT(*) FROM billing_model_rates WHERE model_alias='migration-conflict'").fetchone()[0] == 2
        assert connection.execute("SELECT status,total_micros FROM billing_statements WHERE id='legacy-bill'").fetchone()[:] == ('confirmed', 123456)
        assert connection.execute('PRAGMA foreign_key_check').fetchall() == []
    billing = BillingManager(db)
    assert billing.get_rate('migration-conflict', current_month())['migrationConflict']['status'] == 'pending'
    billing.set_rate('migration-conflict', current_month(), {'inputPerMillionYuan': '0'}, SUPER_ACTOR)
    assert billing.get_rate('migration-conflict', current_month())['migrationConflict'] is None
    with db.connect() as connection:
        assert connection.execute("SELECT status,total_micros FROM billing_statements WHERE id='legacy-bill'").fetchone()[:] == ('confirmed', 123456)
        assert connection.execute("SELECT COUNT(*) FROM billing_model_rates WHERE model_alias='migration-conflict'").fetchone()[0] == 2


def test_sales_snapshot_failure_rolls_back(tmp_path):
    db = Database(tmp_path / 'rollback.db')
    db.initialize()
    with db.connect() as connection:
        connection.execute("DELETE FROM billing_sales_rates")
        connection.execute("DELETE FROM billing_reference_rates")
        connection.execute("DELETE FROM billing_sales_migration_conflicts")
        connection.execute("DELETE FROM app_migrations WHERE id='model-sales-rate-snapshots-v1'")
        connection.execute("CREATE TRIGGER fail_sales_snapshot BEFORE INSERT ON billing_reference_rates BEGIN SELECT RAISE(ABORT, 'snapshot failed'); END")
    with pytest.raises(sqlite3.IntegrityError):
        db.initialize()
    with db.connect() as connection:
        assert connection.execute("SELECT 1 FROM app_migrations WHERE id='model-sales-rate-snapshots-v1'").fetchone() is None
        assert connection.execute('SELECT COUNT(*) FROM billing_reference_rates').fetchone()[0] == 0
        assert connection.execute('SELECT COUNT(*) FROM billing_sales_rates').fetchone()[0] == 0


def test_system_seeded_sales_snapshots_are_deactivated_without_deleting_history(tmp_path):
    db = Database(tmp_path / 'system-sales.db')
    db.initialize()
    with db.connect() as connection:
        connection.execute(
            "INSERT INTO billing_sales_rates(id,model_alias,metric,dimension,effective_month,unit_size,unit_price_micros,created_by) "
            "VALUES ('legacy-system-sale','glm-5.2','input_tokens','',?,1000000,123,'system:volcengine:legacy')",
            (current_month(),),
        )
        connection.execute(
            "INSERT INTO billing_sales_migration_conflicts(model_alias,candidates_json) VALUES (?,?)",
            ('glm-5.2', json.dumps([{'created_by': 'system:volcengine:legacy', 'resolution': '', 'metric': 'input_tokens', 'effective_month': current_month()}])),
        )
        connection.execute("DELETE FROM app_migrations WHERE id='system-reference-rates-not-sales-v1'")

    db.initialize()

    billing = BillingManager(db)
    assert billing.get_rate('glm-5.2', current_month())['configured'] is False
    assert billing.get_rate('glm-5.2', current_month())['migrationConflict'] is None
    with db.connect() as connection:
        legacy = connection.execute("SELECT active,unit_price_micros FROM billing_sales_rates WHERE id='legacy-system-sale'").fetchone()
        assert tuple(legacy) == (0, 123)
        conflict = connection.execute("SELECT status,resolved_by FROM billing_sales_migration_conflicts WHERE model_alias='glm-5.2'").fetchone()
        assert tuple(conflict) == ('resolved', 'system:reference-rates-not-sales')


def test_sales_card_preserves_old_revision_and_zero_is_not_missing(tmp_path):
    db = Database(tmp_path / 'revisions.db')
    db.initialize()
    billing = BillingManager(db)
    month = current_month()
    billing._set_sales_rate('glm-5.2', month, {'inputPerMillionYuan': '0'}, SUPER_ACTOR)
    first = billing._resolved_sales_rates('glm-5.2', month)
    assert any(row['metric'] == 'input_tokens' and row['unit_price_micros'] == 0 for row in first)
    billing._set_sales_rate('glm-5.2', month, {'inputPerMillionYuan': '1.5'}, SUPER_ACTOR)
    second = billing._resolved_sales_rates('glm-5.2', month)
    assert next(row['unit_price_micros'] for row in second if row['metric'] == 'input_tokens') == 1500000
    with db.connect() as connection:
        rows = connection.execute("SELECT unit_price_micros,active FROM billing_sales_rates WHERE model_alias='glm-5.2' AND metric='input_tokens' AND effective_month=? ORDER BY revision", (month,)).fetchall()
        assert [tuple(row) for row in rows][-2:] == [(0, 0), (1500000, 1)]


def test_sales_price_is_shared_by_channels_and_public_discount(tmp_path):
    with relay_client(tmp_path) as client:
        create_project(client, 'price-project')
        billing = client.app.state.billing
        month = current_month()
        billing.set_rate('deepseek-v4-pro', month, {'inputPerMillionYuan': '1.5', 'outputPerMillionYuan': '2'}, SUPER_ACTOR)
        billing.set_project_terms('price-project', month, True, 5000, SUPER_ACTOR)
        def quote(provider):
            return billing.public_rates('price-project', [{'id': 'deepseek-v4-pro', 'provider': provider}], 'deepseek-v4-pro')['data'][0]['prices']
        assert quote('deepseek') == quote('volcengine_ark')
        assert {item['effective_price_yuan'] for item in quote('deepseek')} == {'0.750000', '1.000000'}
        with client.app.state.database.connect() as connection:
            assert billing._rate_for(connection, 'deepseek-v4-pro', 'input_tokens', '', month)['unit_price_micros'] == 1500000


def test_billing_uses_same_sales_price_for_two_channels(tmp_path):
    with relay_client(tmp_path) as client:
        key_id, _, first = provision(client, provider='deepseek', alias='deepseek-v4-pro', upstream_model='ignored')
        relay = client.app.state.provider_relay
        second = relay.create_channel(project_name='relay_project', name='Ark', provider='volcengine_ark', config={}, secret='ark-secret-example-123', actor_id='owner')
        billing = client.app.state.billing
        month = current_month()
        billing.set_rate('deepseek-v4-pro', month, {'inputPerMillionYuan': '2', 'outputPerMillionYuan': '0'}, SUPER_ACTOR)
        billing.set_project_terms('relay_project', month, True, 5000, SUPER_ACTOR)
        with client.app.state.database.connect() as connection:
            for number, channel in enumerate((first, second)):
                connection.execute("INSERT INTO inference_usage(id,request_id,api_key_id,project_name,model_alias,channel_id,status,input_tokens,output_tokens,total_tokens,created_at) VALUES (?,?,?,?,?,?,'succeeded',1000000,0,1000000,?)", (f'use-{number}', f'req-{number}', key_id, 'relay_project', 'deepseek-v4-pro', channel['id'], f'{month}-01 00:00:00'))
        asyncio.run(billing.reconcile())
        with client.app.state.database.connect() as connection:
            items = connection.execute("SELECT status,list_amount_micros,net_amount_micros FROM billing_usage_items WHERE source_id IN ('use-0','use-1') ORDER BY source_id").fetchall()
            assert [tuple(row) for row in items] == [('rated', 2000000, 1000000), ('rated', 2000000, 1000000)]


def test_sales_measurement_uses_real_quantities_and_keeps_unknowns_pending():
    rules = [{'metric': 'input_tokens', 'dimension': ''}, {'metric': 'output_tokens', 'dimension': ''}]
    row = {'modality': 'text', 'provider': 'deepseek', 'model_alias': 'deepseek-v4-pro', 'input_tokens': 10, 'cached_input_tokens': 4, 'output_tokens': 3}
    measured, reason = BillingManager._sales_measurements(row, rules)
    assert reason is None and measured == [('input_tokens', '', Decimal(10)), ('output_tokens', '', Decimal(3))]
    measured, reason = BillingManager._sales_measurements({**row, 'cached_input_tokens': None}, rules + [{'metric': 'cached_input_tokens', 'dimension': ''}])
    assert measured is None and reason == 'cached_usage_unknown'
    image = {'modality': 'image', 'provider': 'modeltop', 'generated_images': 2}
    assert BillingManager._sales_measurements(image, [{'metric': 'image', 'dimension': ''}]) == ([('image', '', Decimal(2))], None)
    assert BillingManager._sales_measurements({**image, 'generated_images': None}, [{'metric': 'image', 'dimension': ''}]) == (None, 'usage_unknown')
    assert BillingManager._sales_measurements(image, [{'metric': 'image', 'dimension': ''}, {'metric': 'input_tokens', 'dimension': ''}]) == (None, 'usage_unsupported')
    video = {'modality': 'video', 'provider': 'modeltop', 'output_tokens': 500, 'billing_metadata_json': '{}'}
    assert BillingManager._sales_measurements(video, [{'metric': 'output_tokens', 'dimension': '720p:no_video'}]) == (None, 'video_input_unknown')
    vega_video = {'modality': 'video', 'provider': 'vega', 'model_alias': 'vega-1.0-pro', 'billing_metadata_json': json.dumps({'containsVideoInput': True, 'resolution': '720p'}), 'metadata_json': json.dumps({'usage': {'vega': {'OutputSeconds': 6, 'InputSeconds': 2}}})}
    assert BillingManager._sales_measurements(vega_video, [{'metric': 'video_second', 'dimension': '720p:video'}]) == ([('video_second', '720p:video', Decimal(8))], None)
    embedding = {'modality': 'embedding', 'model_alias': 'doubao-embedding-vision', 'input_tokens': 12, 'usage_dimension': 'text'}
    assert BillingManager._sales_measurements(embedding, [{'metric':'input_tokens','dimension':''}]) == ([('input_tokens','',Decimal(12))], None)
    audio = {'modality': 'audio', 'capabilities_json': '{"billingMetric":"audio_second"}', 'audio_seconds': 2.5}
    assert BillingManager._sales_measurements(audio, [{'metric':'audio_second','dimension':''}]) == ([('audio_second','',Decimal('2.5'))], None)
    assert BillingManager._sales_measurements({**audio, 'audio_seconds': None}, [{'metric':'audio_second','dimension':''}]) == (None, 'usage_unknown')


def test_old_vega_site_prices_remain_references_until_sales_price_is_set(tmp_path):
    db = Database(tmp_path / 'sites.db')
    db.initialize()
    manager = BillingManager(db)
    rate = manager.get_rate('vega-1.0-lite', current_month())
    assert rate['configured'] is False and rate['migrationConflict'] is None
    assert {rule['dimension'].split(':', 1)[0] for rule in rate['referenceRates']} == {'domestic', 'international'}


def test_sales_price_change_requires_reauthentication_and_is_audited(tmp_path):
    with relay_client(tmp_path) as client:
        password = 'Initial-owner-password!2026'
        changed = 'Updated-owner-password!2026'
        client.app.state.admin_auth.create_initial_super_admin('owner-sales', 'Owner', password=password)
        login = client.post('/api/internal/auth/login', json={'username': 'owner-sales', 'password': password}).json()
        result = client.post('/api/internal/auth/change-password', headers={'X-CSRF-Token': login['csrfToken']}, json={'currentPassword': password, 'newPassword': changed})
        assert result.status_code == 200
        login = client.post('/api/internal/auth/login', json={'username': 'owner-sales', 'password': changed}).json()
        headers = {'X-CSRF-Token': login['csrfToken']}
        setup = client.post('/api/internal/auth/totp/setup', headers=headers).json()
        now = int(time.time())
        client.app.state.admin_auth.clock = lambda: now
        assert client.post('/api/internal/auth/totp/confirm', headers=headers, json={'code': pyotp.TOTP(setup['secret']).at(now)}).status_code == 200
        body = {'effectiveMonth': current_month(), 'prices': {'inputPerMillionYuan': '1', 'outputPerMillionYuan': '2'}, 'currentPassword': 'wrong-password'}
        assert client.put('/api/internal/billing/rates/glm-5.2', headers=headers, json=body).status_code == 401
        result = client.put('/api/internal/billing/rates/glm-5.2', headers=headers, json={**body, 'currentPassword': changed})
        assert result.status_code == 200, result.text
        with client.app.state.database.connect() as connection:
            audit = connection.execute("SELECT after_json FROM admin_audit_logs WHERE action='billing.rate.update' ORDER BY id DESC LIMIT 1").fetchone()
        assert audit is not None and '1.000000' in audit[0] and changed not in audit[0]


def test_channel_metering_reports_compatible_unknown_and_incompatible(tmp_path):
    db = Database(tmp_path / 'metering.db')
    db.initialize()
    manager = BillingManager(db)
    month = current_month()
    manager.set_rate('deepseek-v4-pro', month, {'inputPerMillionYuan': '1', 'outputPerMillionYuan': '2'}, SUPER_ACTOR)
    assert manager.channel_metering('deepseek-v4-pro', 'text', 'deepseek', month)['status'] == 'compatible'
    assert manager.channel_metering('deepseek-v4-pro', 'text', 'volcengine_ark', month)['status'] == 'unknown'
    manager.set_rate('deepseek-v4-pro', month, {'rules': [{'metric': 'image', 'dimension': '', 'unitSize': 1, 'unitPriceYuan': '1'}]}, SUPER_ACTOR)
    result = manager.channel_metering('deepseek-v4-pro', 'text', 'deepseek', month)
    assert result['status'] == 'incompatible' and result['missingMetrics'] == ['image']
