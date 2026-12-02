"""Replace archived receipts with compensating cleanup for Drive failures."""
import os
import re
from urllib.parse import unquote, urlsplit, parse_qs, quote, urlencode

from flask import current_app
from werkzeug.security import safe_join
from app import db
from app.models import PaymentRequest, GoogleDriveUpload
from app.google_drive import destination_for_category, set_document_trashed, DriveStorageError, google_json, access_token, API


def locked_payment(payment_id):
    if db.engine.dialect.name == 'sqlite':
        connection = db.session.connection()
        if not connection.connection.driver_connection.in_transaction:
            connection.exec_driver_sql('BEGIN IMMEDIATE')
    return PaymentRequest.query.filter_by(id=payment_id).populate_existing().with_for_update().first_or_404()


def previous_drive_receipts(payment, allowed_keys=None):
    from app.routes import payment_is_card_already_paid
    allowed_keys=allowed_keys or ({'finance_supporting_documents','finance_payment_receipts'} if payment_is_card_already_paid(payment) else {'finance_payment_receipts'})
    documents = {}
    for link in (payment.payment_proof_url or '').splitlines():
        parsed = urlsplit(link.strip())
        internal = re.fullmatch(r'/finance-requests/drive-documents/([A-Za-z0-9_-]+)', parsed.path)
        direct = re.match(r'/file/d/([A-Za-z0-9_-]+)', parsed.path) if parsed.hostname == 'drive.google.com' else None
        file_id = internal.group(1) if internal else direct.group(1) if direct else (
            parse_qs(parsed.query).get('id', [''])[0] if parsed.hostname == 'drive.google.com' else '')
        if not file_id:
            continue
        document = db.session.get(GoogleDriveUpload, file_id)
        if document and document.payment_request_id == payment.id and document.destination_key in allowed_keys:
            documents[file_id] = document
        elif internal or document:
            raise ValueError('The previous receipt is unavailable or does not belong to this payment. Reload before replacing it.')
        else:
            # Legacy direct Drive links have no upload row. Verify that the file
            # is in the configured receipt folder before touching it.
            destinations=[destination_for_category(category) for category in (['payment_requests','payment_proofs'] if 'finance_supporting_documents' in allowed_keys else ['payment_proofs'])]
            destinations=[item for item in destinations if item is not None]
            if not destinations:
                raise DriveStorageError('Configure the Payment receipts Drive folder before replacing this receipt.')
            try:
                metadata = google_json(API + '/files/' + quote(file_id, safe='') + '?' + urlencode({
                    'fields': 'id,parents,trashed,capabilities(canTrash)', 'supportsAllDrives': 'true'}), bearer=access_token())
            except (OSError, ValueError) as exc:
                raise DriveStorageError('The current Drive receipt could not be verified. Please retry.') from exc
            if metadata.get('id') != file_id or not any(item.folder_id in metadata.get('parents', []) for item in destinations) or metadata.get('trashed') or not metadata.get('capabilities', {}).get('canTrash'):
                raise DriveStorageError('The current receipt must be in the Payment receipts Drive folder and allow moving to trash.')
            documents[file_id] = None
    return list(documents.items())


def replace_receipt(payment, upload, previous):
    from app.routes import save_finance_supporting_document, add_payment_event, finance_upload_root
    if previous is None or previous != (payment.payment_proof_url or ''):
        raise ValueError('The payment receipt changed. Reload and review the current receipt before replacing it.')
    if not upload or not upload.filename:
        raise ValueError('Select exactly one replacement receipt file.')
    upload.stream.seek(0, 2)
    size = upload.stream.tell()
    upload.stream.seek(0)
    if not size:
        raise ValueError('The selected receipt file is empty.')
    from app.routes import payment_is_card_already_paid
    category='payment_requests' if payment_is_card_already_paid(payment) else 'payment_proofs'
    if payment_is_card_already_paid(payment) and destination_for_category(category) is None:
        raise DriveStorageError('Configure the Payment requests Drive folder before uploading a receipt.')
    old_documents = previous_drive_receipts(payment)
    if old_documents and destination_for_category(category) is None:
        raise DriveStorageError('Configure the Payment receipts Drive folder before replacing this receipt.')
    attempted_trash = []
    new_link = ''
    try:
        new_link = save_finance_supporting_document(upload, payment, category=category)
        if not new_link:
            raise ValueError('The replacement receipt could not be saved.')
        for file_id, document in old_documents:
            # Include ambiguous Drive failures in recovery: the PATCH may have succeeded.
            attempted_trash.append(file_id)
            set_document_trashed(file_id)
            if document is not None:
                db.session.delete(document)
        payment.payment_proof_url = new_link
        add_payment_event(payment, 'Payment receipt updated', previous_status=payment.status, new_status=payment.status)
        db.session.commit()
    except Exception:
        db.session.rollback()
        restore_failed = False
        for file_id in reversed(attempted_trash):
            try:
                set_document_trashed(file_id, False)
            except Exception:
                restore_failed = True
                current_app.logger.exception('Could not restore a receipt after failed replacement: %s', file_id)
        # Drive uploads use the existing uncommitted-upload cleanup hook.
        # Remove only this request's new local file if local storage was used.
        path = unquote(urlsplit(new_link).path)
        prefix = '/finance-requests/uploads/'
        if path.startswith(prefix):
            local_path = safe_join(finance_upload_root(), path[len(prefix):])
            if local_path:
                try:
                    os.remove(local_path)
                except OSError:
                    current_app.logger.warning('Could not clean up an uncommitted replacement receipt.')
        if restore_failed:
            raise DriveStorageError('Replacement failed. The original receipt reference was retained, but its Drive file could not be restored. Check Drive trash before retrying.')
        raise


def restore_staged_receipts():
    from flask import g,has_request_context
    if not has_request_context():return
    for ident in reversed(g.pop('_staged_receipt_trash',[])):
        try:set_document_trashed(ident,False)
        except Exception:current_app.logger.exception('Could not restore staged card receipt: %s',ident)


def stage_card_receipt(payment):
    from flask import request,g
    from types import SimpleNamespace
    from app.routes import payment_is_card_already_paid,save_finance_supporting_document
    already_paid=payment_is_card_already_paid(payment)
    old=getattr(payment,'_receipt_before_form','')
    if not already_paid and not getattr(payment,'_was_card_already_paid',False):return
    files=[file for file in request.files.getlist('card_receipt_file') if file and file.filename] if already_paid else []
    if not files and already_paid:return
    old_documents=previous_drive_receipts(SimpleNamespace(id=payment.id,payment_proof_url=old),{'finance_supporting_documents','finance_payment_receipts'})
    if files:
        if len(files)!=1:raise ValueError('Upload exactly one receipt file.')
        if destination_for_category('payment_requests') is None:raise DriveStorageError('Configure the Payment requests Drive folder before uploading a receipt.')
        payment.payment_proof_url=save_finance_supporting_document(files[0],payment,category='payment_requests')
    else:payment.payment_proof_url=''
    for ident,document in old_documents:
        if not hasattr(g,'_staged_receipt_trash'):g._staged_receipt_trash=[]
        g._staged_receipt_trash.append(ident);set_document_trashed(ident)
        if document is not None:db.session.delete(document)


from sqlalchemy import event
from sqlalchemy.orm import Session

@event.listens_for(Session,'after_commit')
def receipts_committed(unit):
    from flask import has_request_context,g
    if has_request_context() and unit is db.session():g.pop('_staged_receipt_trash',None)

@event.listens_for(Session,'after_rollback')
def receipts_rolled_back(unit):
    from flask import has_request_context
    if has_request_context() and unit is db.session():restore_staged_receipts()
