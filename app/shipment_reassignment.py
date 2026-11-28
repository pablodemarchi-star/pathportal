"""Move a session to its current shipment recipient without reopening other sessions."""
import json
from datetime import datetime, timezone
from flask import Blueprint, abort, flash, request, session
from sqlalchemy import event, inspect
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError
from app import db, login_required, validate_csrf
from app.models import (AcademicStaff, ExamSession, ExamSessionSupervisorAssignment,
    ExamSessionExaminerAssignment, ExamSessionInternAssignment, ExamSessionShipmentBundle,
    ExamSessionShipmentBundleSession, ExamSessionShipmentChecklistItem, ShipmentRecipientReassignment)

bp = Blueprint('shipment_reassignment', __name__)
ASSIGNMENTS = (ExamSessionSupervisorAssignment, ExamSessionExaminerAssignment, ExamSessionInternAssignment)
SNAPSHOT_FIELDS = ('bundle_number', 'status', 'delivery_option', 'courier', 'tracking_number',
    'shipping_label_url', 'dispatched_at', 'delivered_at', 'recipient_reviewed_at', 'note')


def pending_reviews(bundle):
    if not bundle or not bundle.id:
        return []
    return ShipmentRecipientReassignment.query.filter_by(bundle_id=bundle.id, status='pending').order_by(
        ShipmentRecipientReassignment.created_at, ShipmentRecipientReassignment.exam_session_id).all()


def actual_recipient(record, unit=None):
    unit = unit or db.session()
    rows = []
    for model in ASSIGNMENTS:
        rows.extend(unit.query(model).filter_by(exam_session_id=record.id).order_by(model.created_on, model.id).all())
    return next((a for a in rows if a.is_shipment_recipient and a.team_member_id
                 and a.participation_status not in {'Declined', 'Cancelled'}), None)


def move_to_recipient(record, unit=None, assigned=None, link=None):
    """Called in the assigning transaction, including before official confirmation."""
    from app import routes as r
    unit = unit or db.session()
    if record.format != 'Onsite' or not record.session_date:
        return False
    link = link or unit.query(ExamSessionShipmentBundleSession).filter_by(exam_session_id=record.id).first()
    if not link:
        return False
    assigned = assigned or actual_recipient(record, unit)
    if not assigned or link.bundle.supervisor_staff_id == assigned.team_member_id:
        return False
    unit.query(AcademicStaff).filter_by(id=assigned.team_member_id).with_for_update().first()
    source = link.bundle
    snapshot = {key: getattr(source, key) for key in SNAPSHOT_FIELDS}
    snapshot.update(recipient=source.supervisor.full_name if source.supervisor else '',
        recipient_id=source.supervisor_staff_id,
        checklist=[{key:getattr(item, key) for key in ('item_key', 'is_checked', 'checked_at', 'checked_by', 'note')}
                   for item in source.checklist_items])
    # Occupied bundles take priority over empty preparation placeholders.
    # A dispatched bundle can receive transferred material after explicit review.
    targets = unit.query(ExamSessionShipmentBundle).filter_by(
        supervisor_staff_id=assigned.team_member_id, bundle_year=record.session_date.year).order_by(
        ExamSessionShipmentBundle.id.desc()).all()
    occupied_ids = {bid for bid, in unit.query(ExamSessionShipmentBundleSession.bundle_id).filter(
        ExamSessionShipmentBundleSession.bundle_id.in_([b.id for b in targets])).distinct()}
    occupied = [b for b in targets if b.id in occupied_ids]
    candidates = occupied or targets
    target = next((b for b in candidates if b.status in r.SHIPMENT_AUTO_MANAGED_STATUSES), None) or next(iter(candidates), None)
    created = target is None
    if created:
        person = unit.get(AcademicStaff, assigned.team_member_id)
        target = r.create_auto_shipment_bundle(person, [], record.session_date.year,
            event_note='Bundle created for a shipment recipient reassignment.')
    review = unit.get(ShipmentRecipientReassignment, record.id)
    if review is None:
        review = ShipmentRecipientReassignment(exam_session=record)
        unit.add(review)
    review.bundle = target
    review.status = 'pending'
    review.target_created = created
    review.snapshot_json = json.dumps(snapshot, default=str)
    review.created_at = datetime.now(timezone.utc)
    review.resolved_at = review.resolved_by = None
    link.bundle = target
    r.shipment_event(source, 'RECIPIENT_SESSION_REMOVED', source.status, source.status,
        f'{record.exam_session_name}: reassigned to {target.supervisor.full_name}. Shipment states retained.')
    r.shipment_event(target, 'RECIPIENT_REVIEW_REQUIRED', target.status, target.status,
        f'{record.exam_session_name}: recipient changed from {snapshot["recipient"]}. Review the material transfer. '
        + json.dumps(snapshot, default=str))
    unit.flush()
    # Keep the source's status, dates, checks and remaining sessions intact.
    if not unit.query(ExamSessionShipmentBundleSession).filter_by(bundle_id=source.id).count():
        r.merge_empty_shipment_bundle(source, target)
    return True


@event.listens_for(Session, 'before_flush')
def track_recipient_edits(unit, *_):
    ids = unit.info.setdefault('_shipment_recipient_edits', set())
    for item in list(unit.new) + list(unit.dirty) + list(unit.deleted):
        if isinstance(item, ASSIGNMENTS) and item.exam_session_id:
            if item in unit.new or item in unit.deleted or any(inspect(item).attrs[key].history.has_changes()
                    for key in ('team_member_id', 'potential_entry_id', 'is_shipment_recipient')):
                ids.add(item.exam_session_id)


@event.listens_for(Session, 'before_commit')
def apply_recipient_edits(unit):
    if unit.info.get('_shipment_reassigning'):
        return
    unit.info['_shipment_reassigning'] = True
    try:
        unit.flush()
        for sid in sorted(unit.info.pop('_shipment_recipient_edits', set())):
            record = unit.get(ExamSession, sid)
            if record:
                move_to_recipient(record, unit)
        unit.flush()
    finally:
        unit.info.pop('_shipment_reassigning', None)


@event.listens_for(Session, 'after_transaction_end')
def clear_recipient_edits(unit, transaction):
    if transaction.parent is None:
        unit.info.pop('_shipment_recipient_edits', None)


def gate_review(sessions):
    from sqlalchemy.orm.attributes import set_committed_value
    unloaded = [record for record in sessions if isinstance(record, ExamSession)
                and 'shipment_reassignment' in inspect(record).unloaded]
    if unloaded:
        rows = {row.exam_session_id:row for row in ShipmentRecipientReassignment.query.filter(
            ShipmentRecipientReassignment.exam_session_id.in_([record.id for record in unloaded])).all()}
        for record in unloaded:
            set_committed_value(record, 'shipment_reassignment', rows.get(record.id))
    return [record.shipment_reassignment for record in sessions
            if getattr(record, 'shipment_reassignment', None) and record.shipment_reassignment.status == 'pending']


def transferred(record):
    row = getattr(record, 'shipment_reassignment', None)
    from app.routes import SHIPMENT_PROTECTED_STATUSES
    return bool(row and row.status == 'transferred' and
                json.loads(row.snapshot_json).get('status') in SHIPMENT_PROTECTED_STATUSES | {'Ready to dispatch'})


def preserve_transfer_evidence(target):
    """Restore a newly formed transfer-only bundle after all its reviews finish."""
    reviews = ShipmentRecipientReassignment.query.filter_by(bundle_id=target.id).all()
    if (target.status != 'Preparing bundle' or not any(row.target_created for row in reviews)
            or any(row.status != 'transferred' for row in reviews)
            or {row.exam_session_id for row in reviews} != {link.exam_session_id for link in target.session_links}):
        return
    snapshots = [json.loads(row.snapshot_json) for row in reviews]
    # Multiple packages from the same original bundle share the same evidence.
    # Different original shipments remain explicitly documented in their events.
    if len({saved.get('bundle_number') for saved in snapshots}) != 1:
        return
    snapshot = snapshots[0]
    for key in SNAPSHOT_FIELDS:
        if key in {'bundle_number', 'note'}:
            continue
        value = snapshot.get(key)
        if key.endswith('_at') and value:
            value = datetime.fromisoformat(value)
        setattr(target, key, value)
    by_key = {item.item_key:item for item in target.checklist_items}
    for saved in snapshot.get('checklist', []):
        item = by_key.get(saved['item_key'])
        if item:
            item.is_checked = saved['is_checked']
            item.checked_at = datetime.fromisoformat(saved['checked_at']) if saved['checked_at'] else None
            item.checked_by, item.note = saved['checked_by'], saved['note']


@bp.before_app_request
def block_pending_shipment_mutations():
    # Server-side protection also covers requests sent outside the disabled UI.
    if request.method != 'POST' or not session.get('user') or not request.endpoint or not request.endpoint.startswith('staff.'):
        return
    args = request.view_args or {}
    names = {'staff.update_shipment_bundle', 'staff.update_shipment_checklist_item', 'staff.update_shipment_bundle_status'}
    bundle = None
    if request.endpoint in names:
        if 'bundle_id' in args:
            bundle = db.session.get(ExamSessionShipmentBundle, args['bundle_id'])
        elif 'item_id' in args:
            item = db.session.get(ExamSessionShipmentChecklistItem, args['item_id'])
            bundle = item.bundle if item else None
    elif request.endpoint == 'staff.create_shipment_bundle':
        link = ExamSessionShipmentBundleSession.query.filter_by(exam_session_id=args.get('session_id')).first()
        bundle = link.bundle if link else None
    if bundle and pending_reviews(bundle):
        abort(409, description='REVIEW REQUIRED: resolve the shipment recipient change before updating this bundle.')


@bp.route('/pre-session-control-tower/sessions/<int:session_id>/shipments/recipient-review', methods=['POST'])
@login_required
def resolve(session_id):
    from app import routes as r
    r.require_menu_edit('pre_session_control_tower')
    if not validate_csrf():
        abort(400, description='Security token expired. Please reopen Shipment.')
    if db.engine.dialect.name == 'sqlite':
        connection = db.session.connection()
        if not connection.connection.driver_connection.in_transaction:
            connection.exec_driver_sql('BEGIN IMMEDIATE')
    review = ShipmentRecipientReassignment.query.filter_by(exam_session_id=session_id).with_for_update().first_or_404()
    if review.status != 'pending' or request.form.get('review_revision') != str(review.revision):
        abort(409, description='This recipient review has changed. Reopen Shipment to continue.')
    record = review.exam_session
    link = ExamSessionShipmentBundleSession.query.filter_by(exam_session_id=session_id).first_or_404()
    assigned = actual_recipient(record)
    if not assigned or link.bundle_id != review.bundle_id or assigned.team_member_id != review.bundle.supervisor_staff_id:
        abort(409, description='The shipment recipient changed. Reopen Shipment to continue.')
    decision = request.form.get('decision')
    if decision not in {'transferred', 'new_shipment'}:
        abort(400, description='Select how the examination materials will be handled.')
    target = review.bundle
    if decision == 'new_shipment':
        if target.status not in r.SHIPMENT_AUTO_MANAGED_STATUSES:
            preparation = ExamSessionShipmentBundle.query.filter(
                ExamSessionShipmentBundle.supervisor_staff_id == target.supervisor_staff_id,
                ExamSessionShipmentBundle.bundle_year == record.session_date.year,
                ExamSessionShipmentBundle.status.in_(r.SHIPMENT_AUTO_MANAGED_STATUSES)).order_by(
                ExamSessionShipmentBundle.id.desc()).first()
            target = preparation or r.create_auto_shipment_bundle(target.supervisor, [], record.session_date.year,
                event_note='New shipment required after changing the shipment recipient.')
            link.bundle = target
            review.bundle = target
        r.reset_regrouped_bundle_checks(target)
        r.update_auto_bundle_deadline(target)
    review.status = decision
    review.resolved_at = datetime.now(timezone.utc)
    review.resolved_by = session.get('user')
    if decision == 'transferred':
        preserve_transfer_evidence(target)
    r.shipment_event(target, 'RECIPIENT_REVIEW_RESOLVED', target.status, target.status,
        f'{record.exam_session_name}: ' + ('Materials already reassigned; no new shipment required.'
            if decision == 'transferred' else 'Prepare a new shipment including this session.'))
    try:
        db.session.commit()
    except StaleDataError:
        db.session.rollback()
        abort(409, description='This recipient review has changed. Reopen Shipment to continue.')
    flash('Shipment recipient review completed.', 'success')
    return r.shipment_control_redirect(record, request.form.get('schedule_status', ''), target.id)
