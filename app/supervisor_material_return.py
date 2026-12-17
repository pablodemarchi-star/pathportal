"""Supervisor equipment checks shared by the actual combined return shipment."""
import hashlib
import json
from datetime import datetime, timezone
from uuid import uuid4

from flask import g, has_app_context, has_request_context, session
from sqlalchemy import event
from sqlalchemy.orm import Session

from app import db
from app.models import (ExamSession, ExamSessionExaminerAssignment, ExamSessionShipmentBundle,
    ExamSessionShipmentBundleSession, ExamSessionSinapsisControl, ExamSessionSinapsisEvent,
    ExamSessionSupervisorAssignment, SupervisorMaterialReturn)
from app.return_arrival import group
from app.staff_return_materials import last_session_role

ITEMS = {'dice': 'Dice', 'speaker': 'Speaker', 'labels': "Orange 'Extra help' labels", 'emergency_pack': 'Emergency pack'}
VERIFY_ACTION = 'Verify all Supervisor materials have been returned'
ISSUE_ACTION = 'Check Supervisor material return issue with Logistics'
EVENTS = {'supervisor_material_return_updated', 'supervisor_material_return_reset'}


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()


def context(members):
    """Use the same final-responsibility rule and pack count as the staff notice."""
    from app.routes import shipment_bundle_pack_count
    supervisors = []
    packs = {}
    for record, _ in members:
        assignments = ExamSessionSupervisorAssignment.query.filter_by(exam_session_id=record.id).order_by(ExamSessionSupervisorAssignment.id).all()
        for assignment in assignments:
            if last_session_role(record, assignment, 'supervisor') != 'Supervisor':
                continue
            link = ExamSessionShipmentBundleSession.query.filter_by(exam_session_id=record.id).first()
            bundle = db.session.get(ExamSessionShipmentBundle, link.bundle_id) if link else None
            if bundle and bundle.id not in packs:
                # A link may have just changed in the same transaction.
                db.session.expire(bundle, ['session_links'])
                packs[bundle.id] = shipment_bundle_pack_count(bundle)
            supervisors.append(dict(session_id=record.id, assignment_id=assignment.id,
                person=[assignment.team_member_id, assignment.potential_entry_id],
                recipient=assignment.is_shipment_recipient, bundle_id=bundle.id if bundle else None,
                count=packs.get(bundle.id) if bundle else None))
    return dict(supervisors=supervisors, members=[dict(id=record.id, date=record.session_date,
        format=record.format, method=control.return_materials_method if control else None,
        handover=control.return_handover_staff_id if control else None,
        received=[control.return_received_date, control.return_received_at, control.return_received_location] if control else None)
        for record, control in members],
        count=sum(packs.values()) if supervisors and all(item['count'] is not None for item in supervisors) else None)


def presentation(members, received, after_exam, due, today, can_edit):
    details = context(members)
    fingerprint = digest(details)
    snapshots = [db.session.get(SupervisorMaterialReturn, record.id) for record, _ in members]
    valid = bool(snapshots and all(item and item.context_hash == fingerprint for item in snapshots))
    valid = valid and len({item.states_json for item in snapshots}) == 1
    states = json.loads(snapshots[0].states_json) if valid else {}
    applicable = bool(details['supervisors'])
    enabled = bool(applicable and received and after_exam)
    if not enabled:
        states = {}
    pending = any(states.get(key) not in {'received', 'not_received'} for key in ITEMS)
    missing = any(states.get(key) == 'not_received' for key in ITEMS)
    completed = bool(enabled and all(states.get(key) == 'received' for key in ITEMS))
    def action(active, department, description):
        return dict(active=bool(active), department=department, description=description,
                    overdue=bool(active and due and today > due))
    return dict(applicable=applicable, enabled=enabled, can_edit=bool(enabled and can_edit),
        completed=completed, started=bool(states), status='Completed' if completed else 'Issue reported' if missing else 'In progress' if states else 'Pending',
        revision=digest([fingerprint, [(item.exam_session_id, item.revision) if item else None for item in snapshots]]),
        items=[dict(key=key, label=f'{label} ({details["count"]} items)' if key in {'dice', 'speaker'} and details['count'] is not None else label,
                    state=states.get(key, '')) for key, label in ITEMS.items()],
        deadline=due.strftime('%d/%m/%Y') if due else '',
        verify_action=action(enabled and pending, 'LOGISTICS', VERIFY_ACTION),
        issue_action=action(enabled and missing, 'ADMIN', ISSUE_ACTION))


def save(members, state, fields):
    """Caller holds the same group locks as Package receipt."""
    if fields.get('materials_revision') != state['revision']:
        raise Conflict('The shipment or material checks changed. Close and reopen Return package to review the latest information.')
    if not state['can_edit']:
        raise PermissionError('Confirm Package receipt before reviewing Supervisor materials.')
    key, value = fields.get('item'), fields.get('value')
    if key not in ITEMS or value not in {'received', 'not_received', ''}:
        raise ValueError('Select a valid Supervisor material and return status.')
    states = {item['key']: item['state'] for item in state['items'] if item['state']}
    previous = states.get(key, '')
    if previous == value:
        return
    if value:
        states[key] = value
    else:
        states.pop(key, None)
    details = context(members)
    fingerprint, revision = digest(details), uuid4().hex
    actor = session.get('user')
    label = next(item['label'] for item in state['items'] if item['key'] == key)
    display = {'received': 'Received', 'not_received': 'Not received', '': 'Pending'}
    for record, control in members:
        snapshot = db.session.get(SupervisorMaterialReturn, record.id)
        if snapshot is None:
            snapshot = SupervisorMaterialReturn(exam_session_id=record.id)
            db.session.add(snapshot)
        snapshot.context_hash = fingerprint
        snapshot.context_json = json.dumps(details, sort_keys=True, default=str)
        snapshot.states_json = json.dumps(states, sort_keys=True)
        snapshot.revision = revision
        snapshot.updated_at = datetime.now(timezone.utc)
        snapshot.updated_by = actor
        db.session.add(ExamSessionSinapsisEvent(sinapsis_control=control,
            event_type='supervisor_material_return_updated', new_status=control.status or 'Not reviewed',
            note=f'Supervisor material return · {label}: {display[previous]} → {display[value]}.', created_by=actor))


class Conflict(ValueError):
    pass


# Persist invalidation when a dependency changes, so restoring an earlier
# configuration cannot silently restore its old confirmations.
DEPENDENCIES = (ExamSession, ExamSessionSupervisorAssignment, ExamSessionExaminerAssignment,
    ExamSessionSinapsisControl, ExamSessionShipmentBundleSession, ExamSessionShipmentBundle)


@event.listens_for(Session, 'before_flush')
def watch_dependencies(unit, *_):
    if has_app_context() and any(isinstance(item, DEPENDENCIES) and
            (item in unit.new or item in unit.deleted or unit.is_modified(item, include_collections=False))
            for item in list(unit.new) + list(unit.dirty) + list(unit.deleted)):
        unit.info['_supervisor_material_dependencies_changed'] = True


@event.listens_for(Session, 'after_flush_postexec')
def invalidate_changed_checks(unit, *_):
    if not has_app_context() or not unit.info.pop('_supervisor_material_dependencies_changed', False):
        return
    g.pop('_return_arrival_rows', None)
    cached = {}
    with unit.no_autoflush:
        snapshots = unit.query(SupervisorMaterialReturn).filter(SupervisorMaterialReturn.context_hash != '').all()
        for snapshot in snapshots:
            record = unit.get(ExamSession, snapshot.exam_session_id)
            if record is None:
                continue
            members = group(record) if record.format == 'Onsite' else [(record, record.sinapsis_control)]
            key = tuple(item.id for item, _ in members)
            if key not in cached:
                cached[key] = digest(context(members))
            if snapshot.context_hash == cached[key]:
                continue
            snapshot.context_hash = ''
            snapshot.revision = uuid4().hex
            snapshot.updated_at = datetime.now(timezone.utc)
            snapshot.updated_by = session.get('user') if has_request_context() else 'System'
            control = unit.query(ExamSessionSinapsisControl).filter_by(exam_session_id=record.id).first()
            if control:
                unit.add(ExamSessionSinapsisEvent(sinapsis_control=control,
                    event_type='supervisor_material_return_reset', new_status=control.status or 'Not reviewed',
                    note='Supervisor material checks reset because the Supervisor responsibility, item quantities, combined return shipment or Package receipt changed.',
                    created_by=snapshot.updated_by))


@event.listens_for(Session, 'after_transaction_end')
def clear_dependency_watch(unit, transaction):
    if transaction.parent is None:
        unit.info.pop('_supervisor_material_dependencies_changed', None)
