"""Private session report uploads into each session's configured pictures folder."""
import re
from dataclasses import dataclass
from types import SimpleNamespace
from urllib.parse import urlsplit
from flask import abort, jsonify, request
from app import db, validate_csrf
from app.models import ExamSession, StaffExamSessionsShare, StaffExamSessionSubmission, StaffSessionReportMedia, StaffExamSessionReport
from app.google_drive import folder_metadata, upload_document, DriveStorageError
from app.staff_report_archives import individual_media_files, MediaArchiveError


@dataclass
class ReportMediaTarget:
    submission_id: int
    request_number: str
    document: object = None


def session_pictures_folder(record):
    try:
        parsed = urlsplit((record.session_pictures_folder_url or '').strip())
        if parsed.scheme != 'https' or parsed.hostname != 'drive.google.com' or parsed.username or parsed.password:
            return ''
        match = re.fullmatch(r'/(?:drive/(?:u/\d+/)?)?folders/([A-Za-z0-9_-]{10,160})/?', parsed.path)
        return match.group(1) if match else ''
    except ValueError:
        return ''


def lock_submission(submission_id):
    if db.engine.dialect.name == 'sqlite':
        connection = db.session.connection()
        if not connection.connection.driver_connection.in_transaction:
            connection.exec_driver_sql('BEGIN IMMEDIATE')
    submission = StaffExamSessionSubmission.query.filter_by(id=submission_id).populate_existing().first()
    if submission:
        db.session.query(ExamSession.id).filter_by(id=submission.exam_session_id).with_for_update().first()
    return submission


def report_for_session(record):
    return StaffExamSessionReport.query.filter_by(exam_session_id=record.id).first()


def media_for_submission(record, submission):
    folder_id = session_pictures_folder(record)
    return (StaffSessionReportMedia.query.join(StaffExamSessionSubmission)
            .filter(StaffExamSessionSubmission.exam_session_id == record.id, StaffSessionReportMedia.folder_id == folder_id)
            .order_by(StaffSessionReportMedia.id).all()) if folder_id else []


def media_view(record, submission):
    return {'folder_configured': bool(session_pictures_folder(record)),
            'files': [{'id': item.id, 'filename': item.filename} for item in media_for_submission(record, submission)]}


def upload_media(token, submission_id, _editing=False):
    from app.routes import staff_submission_assignment, staff_report_available, staff_report_assignment_eligible
    if _editing:
        from app.session_report_edit import require_editor
        require_editor()
    share = StaffExamSessionsShare.query.filter_by(token=token).first_or_404()
    if not validate_csrf():
        return jsonify(ok=False, error='Security token expired. Please reload and try again.'), 400
    submission = lock_submission(submission_id)
    if not submission or submission.share_id != share.id:
        abort(404)
    record = submission.exam_session
    assignment, person_ref = staff_submission_assignment(record, submission.assignment_type, submission.assignment_id)
    if not _editing and (not assignment or person_ref != share.person_ref):
        abort(404)
    if not _editing and (record.format != 'Onsite' or not staff_report_assignment_eligible(record, assignment, submission.assignment_type) or not staff_report_available(record)):
        return jsonify(ok=False, error='Uploads are only available to confirmed eligible staff members during report availability.'), 403
    from app.session_form_access import opened
    if not _editing and report_for_session(record) and not opened(record,'report'):
        return jsonify(ok=False, error='This report has already been submitted. Uploads are locked.'), 409
    if not _editing:
        from app.routes import staff_shared_onsite_report
        if staff_shared_onsite_report(record) and submission.assignment_type != 'examiner':
            return jsonify(ok=False, error='Marketing material must be uploaded by the Examiner.'), 403
    folder_id = session_pictures_folder(record)
    if not folder_id:
        return jsonify(ok=False, error='Session pictures folder is not configured. Please contact Path Examinations.'), 400
    files = [item for item in request.files.getlist('file') if item.filename]
    if len(files) != 1:
        return jsonify(ok=False, error='Please upload one file per upload request.'), 400
    target = ReportMediaTarget(submission.id, f'{record.exam_session_name} - Marketing material')
    try:
        folder_metadata(folder_id)
        for file in individual_media_files(files[0]):
            upload_document(file, target, SimpleNamespace(folder_id=folder_id))
        db.session.commit()
    except MediaArchiveError as error:
        db.session.rollback()
        return jsonify(ok=False, error=str(error)), 400
    except OSError as error:
        db.session.rollback()
        return jsonify(ok=False, error=str(error) if isinstance(error, DriveStorageError) else 'The file could not be uploaded. Please try again.'), 502
    return jsonify(ok=True, files=media_view(record, submission)['files'])
