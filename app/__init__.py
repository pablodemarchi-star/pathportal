import os
import re
import secrets
from functools import wraps

from dotenv import load_dotenv
from flask import Flask, g, redirect, render_template, request, session, url_for
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import text
from werkzeug.security import check_password_hash, generate_password_hash

db = SQLAlchemy()
DEPLOY_SUPERADMIN_EMAIL = "pablo.demarchi@pathexaminations.com"
REMEMBER_LOGIN_COOKIE = "path_remember_login_email"
REMEMBER_LOGIN_MAX_AGE = 60 * 60 * 24 * 365


def migrate_external_journey_audience():
    """Expand the SQLite audience check without changing existing share tokens."""
    schema = db.session.execute(text(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='exam_session_journey_share'"
    )).scalar()
    if not schema:
        return
    updated_schema = re.sub(
        r"audience\s+IN\s*\(\s*'institution'\s*,\s*'public'(?:\s*,\s*'external')?\s*\)",
        "audience IN ('institution', 'public', 'external', 'external_public')", schema,
    )
    if schema == updated_schema:
        return
    indexes = db.session.execute(text(
        "SELECT sql FROM sqlite_master WHERE tbl_name='exam_session_journey_share' "
        "AND type IN ('index', 'trigger') AND sql IS NOT NULL"
    )).scalars().all()
    columns = [row[1] for row in db.session.execute(text("PRAGMA table_info(exam_session_journey_share)"))]
    quoted_columns = ", ".join('"' + column + '"' for column in columns)
    replacement_schema = updated_schema.replace("exam_session_journey_share", "external_journey_share_migration", 1)
    db.session.execute(text(replacement_schema))
    db.session.execute(text(
        f"INSERT INTO external_journey_share_migration ({quoted_columns}) "
        f"SELECT {quoted_columns} FROM exam_session_journey_share"
    ))
    db.session.execute(text("DROP TABLE exam_session_journey_share"))
    db.session.execute(text("ALTER TABLE external_journey_share_migration RENAME TO exam_session_journey_share"))
    for statement in indexes:
        db.session.execute(text(statement))
    db.session.commit()


def create_app():
    load_dotenv()

    app = Flask(__name__, instance_relative_config=True)
    app.config["SECRET_KEY"] = os.getenv("SECRET_KEY") or secrets.token_hex(32)
    app.config["SQLALCHEMY_DATABASE_URI"] = os.getenv(
        "DATABASE_URL", "sqlite:///academic_staff.db"
    )
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

    db.init_app(app)

    from app.models import (
        AcademicStaff,
        AnnualCertificationRecord,
        AnnualMeetingRecord,
        CertificationYearConfiguration,
        ExaminerCertificationAnnualMeetingSelection,
        ExaminerCertificationFut1Selection,
        ExaminerCertificationFut2Selection,
        ExaminerCertificationRemoteTrainingSelection,
        ExaminerCertificationYear,
        ExamSession,
        ExamSessionCommunicationsChecklistItem,
        ExamSessionCommunicationsControl,
        ExamSessionCommunicationsEvent,
        ExamSessionExaminerAssignment,
        ExamSessionFinanceControl,
        ExamSessionFinanceEvent,
        ExamSessionIncident,
        ExamSessionIncidentChecklistItem,
        ExamSessionIncidentEvent,
        ExamSessionIncidentImpactReview,
        ExamSessionIncidentReviewFlag,
        ExamSessionInternAssignment,
        ExamSessionJourneyShare,
        ExamSessionLogistics,
        ExamSessionLogisticsControl,
        ExamSessionLogisticsConcept,
        ExamSessionLogisticsConceptNote,
        ExamSessionLogisticsConceptProvider,
        ExamSessionLogisticsConceptStaffMember,
        ExamSessionMonthlyCandidateTotal,
        ExamSessionMonthlyRegistration,
        ExamSessionPackageChecklistItem,
        ExamSessionPackageEvent,
        ExamSessionPackageUnit,
        ExamSessionScheduleEvent,
        ExamSessionScheduleNote,
        ExamSessionScheduleNoteMention,
        ExamSessionScheduleWorkflow,
        ExamSessionShipmentBundle,
        ExamSessionShipmentBundleSession,
        ExamSessionShipmentChecklistItem,
        ExamSessionShipmentEvent,
        ExamSessionSinapsisChecklistItem,
        ExamSessionSinapsisControl,
        ExamSessionSinapsisEvent,
        ExamSessionStaffingControl,
        ExamSessionSupervisorAssignment,
        ExamSessionYear,
        Fee,
        BillingRequest,
        BillingRequestEvent,
        FinanceConcept,
        FinanceContact,
        FinanceLinkFolder,
        InternStage2Selection,
        InternStage3Selection,
        InternStageAnnualMeetingSelection,
        InternStageFutSelection,
        InternStageRemoteTrainingSelection,
        InternStageYear,
        PotentialEntry,
        PotentialEntryNoteMention,
        PotentialEntryPreassignedExamSession,
        PotentialEntryStatusTrack,
        PaymentRequest,
        PaymentRequestEvent,
        Provider,
        ProviderHistory,
        ProviderType,
        Role,
        StaffMembersSettings,
        StaffPayment,
        StaffPaymentSettings,
        StaffCertificationFut2Selection,
        StaffCertificationFutSelection,
        SupervisorCertificationAnnualMeetingSelection,
        SupervisorCertificationFutSelection,
        SupervisorCertificationRemoteTrainingSelection,
        SupervisorCertificationYear,
        User,
        UserMenuPermission,
        VALID_MENU_PERMISSION_KEYS,
    )
    from app.routes import staff_bp, SINAPSIS_CHECKLIST_ITEMS

    app.register_blueprint(staff_bp)
    from app.shipment_reassignment import bp as shipment_reassignment_bp
    app.register_blueprint(shipment_reassignment_bp)
    from app.exam_records import exam_records_bp
    app.register_blueprint(exam_records_bp)
    from app.post_attendance import attendance_bp
    from app.results_celebration import bp as results_celebration_bp
    app.register_blueprint(results_celebration_bp)
    from app import absence_submissions
    from app import attendance_notifications
    app.register_blueprint(attendance_bp)
    from app.certificate_issuance import bp as certificate_issuance_bp, can_access as certificate_issuance_can_access
    app.register_blueprint(certificate_issuance_bp)
    app.jinja_env.globals["certificate_issuance_can_access"] = certificate_issuance_can_access
    from app.exam_centre_feedback import feedback_bp, feedback_requirements
    app.register_blueprint(feedback_bp)
    from app.reimbursements import bp as reimbursements_bp, menu_count as staff_payments_menu_count
    app.register_blueprint(reimbursements_bp)
    app.jinja_env.globals['staff_payments_menu_count']=staff_payments_menu_count
    app.jinja_env.globals['feedback_requirements']=feedback_requirements
    from app.quality_control import quality_bp
    from app import process_timing
    app.register_blueprint(quality_bp)
    from app.google_mail import google_mail_bp
    app.register_blueprint(google_mail_bp)
    from app.google_drive import drive_bp
    app.register_blueprint(drive_bp)
    from app.staff_invoices import staff_invoices_bp
    app.register_blueprint(staff_invoices_bp)
    from app.staff_feedback import bp as staff_feedback_bp
    app.register_blueprint(staff_feedback_bp)
    from app.team_feedback import bp as team_feedback_bp, dashboard_card, is_management
    app.register_blueprint(team_feedback_bp)
    app.jinja_env.globals['team_feedback_dashboard'] = dashboard_card
    app.jinja_env.globals['team_feedback_management'] = is_management
    from app.staff_id_documents import staff_id_documents_bp
    app.register_blueprint(staff_id_documents_bp)
    from app.staff_logistics import bp as staff_logistics_bp
    app.register_blueprint(staff_logistics_bp)
    from app.staff_logistics import card_views as logistics_card_views
    app.jinja_env.globals['logistics_card_views'] = logistics_card_views
    from app.return_labels import return_labels_bp
    app.register_blueprint(return_labels_bp)
    from app.return_arrival import bp as return_arrival_bp
    app.register_blueprint(return_arrival_bp)
    from app.return_package import bp as return_package_bp
    app.register_blueprint(return_package_bp)
    from app.package_review import bp as package_review_bp
    app.register_blueprint(package_review_bp)
    from app.digitalisation_bundles import bp as digitalisation_bundles_bp
    app.register_blueprint(digitalisation_bundles_bp)
    from app.shipped_packages import bp as shipped_packages_bp
    app.register_blueprint(shipped_packages_bp)
    from app.digitalisation_process import bp as digitalisation_process_bp
    app.register_blueprint(digitalisation_process_bp)
    from app.submitted_exams import bp as submitted_exams_bp
    app.register_blueprint(submitted_exams_bp)
    from app.shared_staff_report import bp as shared_staff_report_bp
    app.register_blueprint(shared_staff_report_bp)
    from app.announcements import bp as announcements_bp
    app.register_blueprint(announcements_bp)
    from app.announcement_playback import bp as announcement_playback_bp
    app.register_blueprint(announcement_playback_bp)
    from app.pen_arrangements import pen_bp
    app.register_blueprint(pen_bp)
    from app.finance_completion import completion_bp
    app.register_blueprint(completion_bp)
    from app.payee_notifications import payee_bp
    app.register_blueprint(payee_bp)
    from app.finance_agenda import agenda_bp
    app.register_blueprint(agenda_bp)
    from app.marketing_material import marketing_bp
    app.register_blueprint(marketing_bp)

    @app.before_request
    def load_user():
        g.user = session.get("user")
        g.user_id = session.get("user_id")
        g.user_department = session.get("user_department")
        g.is_admin = session.get("user_department") == "Admin"
        g.current_user = None
        if g.user_id:
            current_user = User.query.get(g.user_id)
            if current_user and current_user.email == session.get("user_email"):
                g.current_user = current_user

    from app.tower_live import live_bp, guard_tower_edit, finish_tower_edit
    app.register_blueprint(live_bp)
    app.before_request(guard_tower_edit)
    app.after_request(finish_tower_edit)

    @app.after_request
    def set_security_headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        if request.args.get("session_modal"):
            response.headers["Cache-Control"] = "no-store"
        response.headers["X-Frame-Options"] = (
            "SAMEORIGIN" if (request.endpoint == "staff.exam_session_planner"
            and request.args.get("session_fullscreen") == "1" and request.args.get("staff_card"))
            or (request.endpoint in {"staff.pre_session_control_tower", "staff.pre_online_session_control_tower", "staff.my_actions"} and request.args.get("session_modal"))
            or request.endpoint in {"staff_invoices.preview", "staff_id_documents.preview", "quality_control.edit_session_report"}
            else "DENY"
        )
        response.headers["Referrer-Policy"] = "no-referrer" if request.endpoint in {"pen_arrangements.staff_document", "staff.staff_exam_sessions", "staff_invoices.upload", "staff_invoices.upload_csrf", "staff_invoices.download", "staff_invoices.preview", "staff_invoices.remove", "results_celebration.view", "results_celebration.status", "results_celebration.poster"} else "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        if request.endpoint in {"staff.shared_path_session_journey", "staff.path_session_journey", "staff.preview_path_session_journey"}:
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if g.user:
            return redirect(url_for("staff.dashboard"))

        error = None
        remembered_email = request.cookies.get(REMEMBER_LOGIN_COOKIE, "")
        if request.method == "POST":
            finance_review_next = session.get("finance_email_review_next", "")
            if not re.fullmatch(r"(?:/finance-requests/payment-requests/\d+/email-review/(approve|reject|needs_correction|set_amount)\?review_event_id=\d+|/finance-requests/completion/\d+/(en|sp))", finance_review_next):
                finance_review_next = ""
            email_or_username = request.form.get("email", request.form.get("username", "")).strip()
            password = request.form.get("password", "")
            remember_login = request.form.get("remember") == "1"
            normalized_email = email_or_username.lower()

            if User.query.count():
                user = User.query.filter_by(email=normalized_email).first()
                if user and user.is_active and check_password_hash(user.password_hash, password):
                    session.clear()
                    session.permanent = remember_login
                    session["user"] = user.full_name
                    session["user_id"] = user.id
                    session["user_full_name"] = user.full_name
                    session["user_email"] = user.email
                    session["user_department"] = user.department
                    session["csrf_token"] = secrets.token_urlsafe(32)
                    response = redirect(finance_review_next or url_for("staff.dashboard"))
                    if remember_login:
                        response.set_cookie(
                            REMEMBER_LOGIN_COOKIE,
                            user.email,
                            max_age=REMEMBER_LOGIN_MAX_AGE,
                            httponly=True,
                            samesite="Lax",
                        )
                    else:
                        response.delete_cookie(REMEMBER_LOGIN_COOKIE, samesite="Lax")
                    return response
                error = "Invalid email or password."
            else:
                expected_username = os.getenv("ADMIN_USERNAME", "admin")
                password_hash = os.getenv("ADMIN_PASSWORD_HASH", "")

                if not password_hash or "replace-this-with-a-generated-hash" in password_hash:
                    password_hash = generate_password_hash("admin123", method="pbkdf2:sha256")

                if email_or_username == expected_username and check_password_hash(password_hash, password):
                    session.clear()
                    session.permanent = remember_login
                    session["user"] = expected_username
                    session["user_full_name"] = expected_username
                    session["user_email"] = ""
                    session["user_department"] = "Admin"
                    session["csrf_token"] = secrets.token_urlsafe(32)
                    response = redirect(finance_review_next or url_for("staff.dashboard"))
                    if remember_login:
                        response.set_cookie(
                            REMEMBER_LOGIN_COOKIE,
                            expected_username,
                            max_age=REMEMBER_LOGIN_MAX_AGE,
                            httponly=True,
                            samesite="Lax",
                        )
                    else:
                        response.delete_cookie(REMEMBER_LOGIN_COOKIE, samesite="Lax")
                    return response

                error = "Invalid email or password."
            remembered_email = email_or_username if remember_login else remembered_email

        return render_template("login.html", error=error, remembered_email=remembered_email)

    @app.route("/logout", methods=["POST"])
    def logout():
        session.clear()
        return redirect(url_for("login"))

    @app.errorhandler(403)
    def access_denied(error):
        message = getattr(error, "description", None) or "Your account does not have permission to perform this action."
        return render_template(
            "errors/403.html",
            message=message,
            previous_url=request.referrer,
            current_menu_key="",
            current_menu_can_view=False,
            current_menu_can_edit=False,
            current_user_is_view_only=False,
        ), 403

    with app.app_context():
        db.create_all()
        from app.schema_migrations import migrate_certificate_initial_message
        migrate_certificate_initial_message()
        from app.schema_migrations import migrate_certificate_notification
        migrate_certificate_notification()
        from app.schema_migrations import migrate_certificate_record
        migrate_certificate_record()
        from app.schema_migrations import migrate_certificate_digital_choice
        migrate_certificate_digital_choice()
        from app.schema_migrations import migrate_certificate_dispatch
        migrate_certificate_dispatch()
        from app.schema_migrations import migrate_results_release
        migrate_results_release()
        from app.schema_migrations import migrate_reimbursement_pending_status
        migrate_reimbursement_pending_status()
        from app.schema_migrations import migrate_marketing_visibility
        migrate_marketing_visibility()
        from app.schema_migrations import migrate_pen_no_arrangements
        migrate_pen_no_arrangements()
        from app.staff_logistics import ensure_schema as ensure_staff_logistics_schema
        ensure_staff_logistics_schema()
        from app.schema_migrations import migrate_absence_reviews
        migrate_absence_reviews()
        from app.schema_migrations import migrate_attendance_review_notification
        migrate_attendance_review_notification()
        from app.schema_migrations import migrate_attendance_tracking
        migrate_attendance_tracking()
        from app.schema_migrations import migrate_absence_rescheduling
        migrate_absence_rescheduling()
        from app.schema_migrations import migrate_staff_session_report_attendance
        migrate_staff_session_report_attendance()
        from app.schema_migrations import migrate_staff_report_components
        migrate_staff_report_components()
        from app.schema_migrations import migrate_session_scoped_staff_reports
        migrate_session_scoped_staff_reports()
        from app.schema_migrations import migrate_process_timing
        migrate_process_timing()
        from app.schema_migrations import migrate_payee_notification_preferences
        migrate_payee_notification_preferences()
        from app.schema_migrations import migrate_staff_id_expiry
        migrate_staff_id_expiry()
        from app.schema_migrations import migrate_finance_completion_events
        migrate_finance_completion_events()
        db.session.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS uq_staff_invoice_share_year ON google_drive_staff_invoice_upload (share_id, year)"))
        db.session.commit()
        schedule_event_columns = {row[1] for row in db.session.execute(text("PRAGMA table_info(exam_session_schedule_event)"))}
        if "approval_notification_acknowledged" not in schedule_event_columns:
            db.session.execute(text("ALTER TABLE exam_session_schedule_event ADD COLUMN approval_notification_acknowledged BOOLEAN NOT NULL DEFAULT 0"))
        logistics_columns = {row[1] for row in db.session.execute(text("PRAGMA table_info(exam_session_logistics_concept)"))}
        if "instructions_html" not in logistics_columns:
            db.session.execute(text("ALTER TABLE exam_session_logistics_concept ADD COLUMN instructions_html TEXT NOT NULL DEFAULT ''"))
        if "instructions_title" not in logistics_columns:
            db.session.execute(text("ALTER TABLE exam_session_logistics_concept ADD COLUMN instructions_title VARCHAR(200) NOT NULL DEFAULT ''"))
        end_check_columns = {row[1] for row in db.session.execute(text("PRAGMA table_info(staff_exam_session_end_checks)"))}
        for column in ("end_report", "centre_feedback", "printed_attendance"):
            if column not in end_check_columns:
                db.session.execute(text(f"ALTER TABLE staff_exam_session_end_checks ADD COLUMN {column} BOOLEAN NOT NULL DEFAULT 0"))

        journey_session_columns = {row[1] for row in db.session.execute(text("PRAGMA table_info(exam_session)"))}
        if "package_incident_previous_states" not in journey_session_columns:
            db.session.execute(text("ALTER TABLE exam_session ADD COLUMN package_incident_previous_states TEXT NOT NULL DEFAULT '{}'"))
        for field in ("public_journey_schedule_access", "public_journey_entry_slips_access"):
            if field not in journey_session_columns:
                db.session.execute(text(f"ALTER TABLE exam_session ADD COLUMN {field} BOOLEAN NOT NULL DEFAULT 0"))
        attendance_request_columns = {row[1] for row in db.session.execute(text("PRAGMA table_info(exam_session_attendance_request)"))}
        if "included_sessions_json" not in attendance_request_columns:
            db.session.execute(text("ALTER TABLE exam_session_attendance_request ADD COLUMN included_sessions_json TEXT NOT NULL DEFAULT '[]'"))
        sinapsis_control_columns = {row[1] for row in db.session.execute(text("PRAGMA table_info(exam_session_sinapsis_control)"))}
        if "return_materials_method" not in sinapsis_control_columns:
            db.session.execute(text("ALTER TABLE exam_session_sinapsis_control ADD COLUMN return_materials_method VARCHAR(60)"))
        if "combined_return_drop_off_address_url" not in sinapsis_control_columns:
            db.session.execute(text("ALTER TABLE exam_session_sinapsis_control ADD COLUMN combined_return_drop_off_address_url VARCHAR(2000)"))
        if "return_drop_off_address_url" not in sinapsis_control_columns:
            db.session.execute(text("ALTER TABLE exam_session_sinapsis_control ADD COLUMN return_drop_off_address_url VARCHAR(2000)"))
        if "return_materials_label_url" not in sinapsis_control_columns:
            db.session.execute(text("ALTER TABLE exam_session_sinapsis_control ADD COLUMN return_materials_label_url VARCHAR(2000)"))
        if "combined_return_materials_label_url" not in sinapsis_control_columns:
            db.session.execute(text("ALTER TABLE exam_session_sinapsis_control ADD COLUMN combined_return_materials_label_url VARCHAR(2000)"))
        if "combined_return_session_ids_json" not in sinapsis_control_columns:
            db.session.execute(text("ALTER TABLE exam_session_sinapsis_control ADD COLUMN combined_return_session_ids_json TEXT NOT NULL DEFAULT '[]'"))
        if "return_materials_local_override" not in sinapsis_control_columns:
            db.session.execute(text("ALTER TABLE exam_session_sinapsis_control ADD COLUMN return_materials_local_override BOOLEAN NOT NULL DEFAULT 0"))
        if "return_handover_staff_id" not in sinapsis_control_columns:
            db.session.execute(text("ALTER TABLE exam_session_sinapsis_control ADD COLUMN return_handover_staff_id INTEGER REFERENCES academic_staff(id)"))
        sinapsis_checklist_columns = {row[1] for row in db.session.execute(text("PRAGMA table_info(exam_session_sinapsis_checklist_item)"))}
        if "needs_review" not in sinapsis_checklist_columns:
            db.session.execute(text("ALTER TABLE exam_session_sinapsis_checklist_item ADD COLUMN needs_review BOOLEAN NOT NULL DEFAULT 0"))
        for checklist_item in SINAPSIS_CHECKLIST_ITEMS:
            if checklist_item["key"] not in {"modules_configured", "staff_assigned", "attendance_enabled", "marks_upload_enabled"}:
                continue
            db.session.execute(text("UPDATE exam_session_sinapsis_checklist_item SET label = :label, description = :description WHERE item_key = :item_key"),
                {"label": checklist_item["label"], "description": checklist_item["description"], "item_key": checklist_item["key"]})
        finance_columns = {row[1] for row in db.session.execute(text("PRAGMA table_info(exam_session_finance_control)"))}
        from app.schema_migrations import migrate_final_checks_workflow
        migrate_final_checks_workflow()
        if "comments" not in finance_columns:
            db.session.execute(text("ALTER TABLE exam_session_finance_control ADD COLUMN comments TEXT NOT NULL DEFAULT ''"))
        if "additional_institutions" not in finance_columns:
            db.session.execute(text("ALTER TABLE exam_session_finance_control ADD COLUMN additional_institutions TEXT NOT NULL DEFAULT '[]'"))
        if "institutions_confirmed_with_admin" not in finance_columns:
            db.session.execute(text("ALTER TABLE exam_session_finance_control ADD COLUMN institutions_confirmed_with_admin BOOLEAN NOT NULL DEFAULT 0"))
        db.session.commit()
        user_menu_permission_sql = db.session.execute(
            text("SELECT sql FROM sqlite_master WHERE type='table' AND name='user_menu_permission'")
        ).scalar()
        menu_permission_key_sql = ", ".join(f"'{menu_key}'" for menu_key in VALID_MENU_PERMISSION_KEYS)
        if user_menu_permission_sql and (
            "'finance_requests'" not in user_menu_permission_sql
            or "'potential_entries'" not in user_menu_permission_sql
            or "'path_session_journey'" not in user_menu_permission_sql
            or "'quality_control'" not in user_menu_permission_sql
            or "'certificate_issuance'" not in user_menu_permission_sql
        ):
            db.session.execute(text("ALTER TABLE user_menu_permission RENAME TO user_menu_permission_legacy"))
            db.session.execute(text(f"""
                CREATE TABLE user_menu_permission (
                    id INTEGER NOT NULL,
                    user_id INTEGER NOT NULL,
                    menu_key VARCHAR(80) NOT NULL,
                    can_view BOOLEAN NOT NULL,
                    can_edit BOOLEAN NOT NULL,
                    can_manage_permissions BOOLEAN NOT NULL,
                    created_at DATETIME NOT NULL,
                    updated_at DATETIME NOT NULL,
                    PRIMARY KEY (id),
                    CONSTRAINT uq_user_menu_permission_user_menu UNIQUE (user_id, menu_key),
                    FOREIGN KEY(user_id) REFERENCES app_user (id),
                    CONSTRAINT ck_user_menu_permission_menu_key CHECK (menu_key IN ({menu_permission_key_sql})),
                    CONSTRAINT ck_user_menu_permission_edit_implies_view CHECK (can_edit = 0 OR can_view = 1)
                )
            """))
            db.session.execute(text(f"""
                INSERT INTO user_menu_permission (
                    id, user_id, menu_key, can_view, can_edit, can_manage_permissions, created_at, updated_at
                )
                SELECT id, user_id, menu_key, can_view, can_edit, can_manage_permissions, created_at, updated_at
                FROM user_menu_permission_legacy
                WHERE menu_key IN ({menu_permission_key_sql})
            """))
            db.session.execute(text("""
                INSERT OR IGNORE INTO user_menu_permission (
                    user_id, menu_key, can_view, can_edit, can_manage_permissions, created_at, updated_at
                )
                SELECT user_id, 'potential_entries', can_view, can_edit, can_manage_permissions, created_at, updated_at
                FROM user_menu_permission_legacy
                WHERE menu_key = 'staff_members'
            """))
            db.session.execute(text("DROP TABLE user_menu_permission_legacy"))
            db.session.commit()
        app_user_columns = {
            row[1] for row in db.session.execute(text("PRAGMA table_info(app_user)"))
        }
        if app_user_columns and "is_superadmin" not in app_user_columns:
            db.session.execute(text("ALTER TABLE app_user ADD COLUMN is_superadmin BOOLEAN NOT NULL DEFAULT 0"))
            db.session.commit()
        if app_user_columns and "can_only_be_edited_by_superadmin" not in app_user_columns:
            db.session.execute(text("ALTER TABLE app_user ADD COLUMN can_only_be_edited_by_superadmin BOOLEAN NOT NULL DEFAULT 0"))
            db.session.commit()
        user_menu_permission_columns = {
            row[1] for row in db.session.execute(text("PRAGMA table_info(user_menu_permission)"))
        }
        if user_menu_permission_columns and "can_manage_permissions" not in user_menu_permission_columns:
            db.session.execute(text("ALTER TABLE user_menu_permission ADD COLUMN can_manage_permissions BOOLEAN NOT NULL DEFAULT 0"))
            db.session.commit()
        fee_columns = {
            row[1] for row in db.session.execute(text("PRAGMA table_info(fee)"))
        }
        if fee_columns and "valid_through" not in fee_columns:
            db.session.execute(text("ALTER TABLE fee ADD COLUMN valid_through TEXT NOT NULL DEFAULT '[]'"))
            db.session.commit()
        payment_request_columns = {
            row[1] for row in db.session.execute(text("PRAGMA table_info(payment_request)"))
        }
        if payment_request_columns and "payment_date_mode" not in payment_request_columns:
            db.session.execute(text("ALTER TABLE payment_request ADD COLUMN payment_date_mode VARCHAR(20) NOT NULL DEFAULT 'asap'"))
            db.session.execute(text("UPDATE payment_request SET payment_date_mode = 'specific' WHERE scheduled_payment_date IS NOT NULL"))
            db.session.commit()
            payment_request_columns.add("payment_date_mode")
        if payment_request_columns and "logistics_concept_id" not in payment_request_columns:
            db.session.execute(text("ALTER TABLE payment_request ADD COLUMN logistics_concept_id INTEGER"))
            db.session.commit()
            payment_request_columns.add("logistics_concept_id")
        billing_request_columns = {
            row[1] for row in db.session.execute(text("PRAGMA table_info(billing_request)"))
        }
        if billing_request_columns and "client_tax_id" not in billing_request_columns:
            db.session.execute(text("ALTER TABLE billing_request ADD COLUMN client_tax_id VARCHAR(80)"))
            db.session.commit()
        if billing_request_columns and "vat_status_invoice_type" not in billing_request_columns:
            db.session.execute(text("ALTER TABLE billing_request ADD COLUMN vat_status_invoice_type VARCHAR(80)"))
            db.session.commit()
        if billing_request_columns and "client_full_address" not in billing_request_columns:
            db.session.execute(text("ALTER TABLE billing_request ADD COLUMN client_full_address VARCHAR(500)"))
            db.session.commit()
        if billing_request_columns and "is_archived" not in billing_request_columns:
            db.session.execute(text("ALTER TABLE billing_request ADD COLUMN is_archived BOOLEAN NOT NULL DEFAULT 0"))
            db.session.commit()
        if billing_request_columns and "archived_at" not in billing_request_columns:
            db.session.execute(text("ALTER TABLE billing_request ADD COLUMN archived_at DATETIME"))
            db.session.commit()
        if billing_request_columns and "archived_by_user_id" not in billing_request_columns:
            db.session.execute(text("ALTER TABLE billing_request ADD COLUMN archived_by_user_id INTEGER"))
            db.session.commit()
        if billing_request_columns and "archived_by_department" not in billing_request_columns:
            db.session.execute(text("ALTER TABLE billing_request ADD COLUMN archived_by_department VARCHAR(40)"))
            db.session.commit()
        finance_client_contact_columns = {
            row[1] for row in db.session.execute(text("PRAGMA table_info(finance_client_contact)"))
        }
        if finance_client_contact_columns and "client_tax_id" not in finance_client_contact_columns:
            db.session.execute(text("ALTER TABLE finance_client_contact ADD COLUMN client_tax_id VARCHAR(80)"))
            db.session.commit()
        if finance_client_contact_columns and "vat_status_invoice_type" not in finance_client_contact_columns:
            db.session.execute(text("ALTER TABLE finance_client_contact ADD COLUMN vat_status_invoice_type VARCHAR(80)"))
            db.session.commit()
        if finance_client_contact_columns and "client_full_address" not in finance_client_contact_columns:
            db.session.execute(text("ALTER TABLE finance_client_contact ADD COLUMN client_full_address VARCHAR(500)"))
            db.session.commit()
        certification_year_configuration_columns = {
            row[1] for row in db.session.execute(text("PRAGMA table_info(certification_year_configuration)"))
        }
        if certification_year_configuration_columns and "annual_meeting_time" not in certification_year_configuration_columns:
            db.session.execute(text("ALTER TABLE certification_year_configuration ADD COLUMN annual_meeting_time TIME"))
            db.session.commit()
        if certification_year_configuration_columns and "supervisor_guideline_url" not in certification_year_configuration_columns:
            db.session.execute(text("ALTER TABLE certification_year_configuration ADD COLUMN supervisor_guideline_url VARCHAR(500) DEFAULT '' NOT NULL"))
            db.session.commit()
        for column_name in ("supervisor_online_guideline_url", "supervisor_online_centre_guideline_url", "emergency_contact_guideline_url", "remote_supervisor_guideline_url"):
            if certification_year_configuration_columns and column_name not in certification_year_configuration_columns:
                db.session.execute(text(f"ALTER TABLE certification_year_configuration ADD COLUMN {column_name} VARCHAR(500) DEFAULT '' NOT NULL"))
                db.session.commit()
        if certification_year_configuration_columns and "backup_material_for_examiners_url" not in certification_year_configuration_columns:
            db.session.execute(text("ALTER TABLE certification_year_configuration ADD COLUMN backup_material_for_examiners_url VARCHAR(500) DEFAULT '' NOT NULL"))
            db.session.commit()
        if certification_year_configuration_columns and "examiner_guideline_url" not in certification_year_configuration_columns:
            db.session.execute(text("ALTER TABLE certification_year_configuration ADD COLUMN examiner_guideline_url VARCHAR(500) DEFAULT '' NOT NULL"))
            db.session.commit()
        if certification_year_configuration_columns and "examiner_online_guideline_url" not in certification_year_configuration_columns:
            db.session.execute(text("ALTER TABLE certification_year_configuration ADD COLUMN examiner_online_guideline_url VARCHAR(500) DEFAULT '' NOT NULL"))
            db.session.commit()
        if certification_year_configuration_columns and "material_for_examiners_url" not in certification_year_configuration_columns:
            db.session.execute(text("ALTER TABLE certification_year_configuration ADD COLUMN material_for_examiners_url VARCHAR(500) DEFAULT '' NOT NULL"))
            db.session.commit()
        potential_entry_columns = {
            row[1] for row in db.session.execute(text("PRAGMA table_info(potential_entry)"))
        }
        staff_members_settings_columns = {
            row[1] for row in db.session.execute(text("PRAGMA table_info(staff_members_settings)"))
        }
        if staff_members_settings_columns and "upcoming_induction_session_options" not in staff_members_settings_columns:
            db.session.execute(text("ALTER TABLE staff_members_settings ADD COLUMN upcoming_induction_session_options TEXT"))
            db.session.commit()
        if potential_entry_columns and "interview_invitation_sent" not in potential_entry_columns:
            db.session.execute(text("ALTER TABLE potential_entry ADD COLUMN interview_invitation_sent BOOLEAN NOT NULL DEFAULT 0"))
            db.session.commit()
        if potential_entry_columns and "department" not in potential_entry_columns:
            db.session.execute(text("ALTER TABLE potential_entry ADD COLUMN department VARCHAR(40) NOT NULL DEFAULT 'Admissions'"))
            db.session.commit()
        if potential_entry_columns and "updated_on" not in potential_entry_columns:
            db.session.execute(text("ALTER TABLE potential_entry ADD COLUMN updated_on DATETIME"))
            db.session.execute(text("UPDATE potential_entry SET updated_on = COALESCE(created_on, CURRENT_TIMESTAMP) WHERE updated_on IS NULL"))
            db.session.commit()
        staffing_note_context_tables = (
            "exam_session_staffing_note",
            "exam_session_staffing_note_mention",
        )
        for table_name in staffing_note_context_tables:
            table_columns = {
                row[1] for row in db.session.execute(text(f"PRAGMA table_info({table_name})"))
            }
            if table_columns and "note_context" not in table_columns:
                db.session.execute(text(f"ALTER TABLE {table_name} ADD COLUMN note_context VARCHAR(40) NOT NULL DEFAULT 'staffing'"))
                db.session.commit()
        note_metadata_columns = {
            "from_user_id": "INTEGER",
            "from_full_name": "VARCHAR(160)",
            "from_department": "VARCHAR(40)",
            "to_user_id": "INTEGER",
            "to_full_name": "VARCHAR(160)",
            "to_department": "VARCHAR(40)",
            "updated_on": "DATETIME",
        }
        for table_name in ("provider_history", "exam_session_logistics_concept_note"):
            table_columns = {
                row[1] for row in db.session.execute(text(f"PRAGMA table_info({table_name})"))
            }
            for column_name, column_type in note_metadata_columns.items():
                if table_columns and column_name not in table_columns:
                    db.session.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {column_name} {column_type}"))
                    if column_name == "updated_on":
                        db.session.execute(text(f"UPDATE {table_name} SET updated_on = COALESCE(created_on, CURRENT_TIMESTAMP) WHERE updated_on IS NULL"))
                    db.session.commit()
        db.session.execute(text("""
            CREATE TABLE IF NOT EXISTS potential_entry_note_mention (
                id INTEGER PRIMARY KEY,
                note_id VARCHAR(64) NOT NULL,
                related_entity_type VARCHAR(80) NOT NULL DEFAULT 'Potential entry',
                related_entity_id INTEGER NOT NULL,
                potential_entry_id INTEGER NOT NULL,
                from_user_id INTEGER,
                from_full_name VARCHAR(160),
                from_department VARCHAR(40),
                to_user_id INTEGER,
                to_full_name VARCHAR(160),
                to_department VARCHAR(40),
                comment_text TEXT NOT NULL,
                is_read BOOLEAN NOT NULL DEFAULT 0,
                read_by_user_id INTEGER,
                read_on DATETIME,
                created_on DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_on DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(potential_entry_id) REFERENCES potential_entry (id) ON DELETE CASCADE,
                FOREIGN KEY(from_user_id) REFERENCES app_user (id),
                FOREIGN KEY(to_user_id) REFERENCES app_user (id),
                FOREIGN KEY(read_by_user_id) REFERENCES app_user (id)
            )
        """))
        note_mention_indexes = list(db.session.execute(text("PRAGMA index_list(potential_entry_note_mention)")))
        has_legacy_note_unique = False
        for index_row in note_mention_indexes:
            index_name = index_row[1]
            is_unique = bool(index_row[2])
            index_columns = [
                column_row[2]
                for column_row in db.session.execute(text(f"PRAGMA index_info('{index_name}')"))
            ]
            if is_unique and index_columns == ["note_id"]:
                has_legacy_note_unique = True
                break
        if has_legacy_note_unique:
            db.session.execute(text("PRAGMA foreign_keys=OFF"))
            db.session.execute(text("ALTER TABLE potential_entry_note_mention RENAME TO potential_entry_note_mention_old"))
            db.session.execute(text("""
                CREATE TABLE potential_entry_note_mention (
                    id INTEGER PRIMARY KEY,
                    note_id VARCHAR(64) NOT NULL,
                    related_entity_type VARCHAR(80) NOT NULL DEFAULT 'Potential entry',
                    related_entity_id INTEGER NOT NULL,
                    potential_entry_id INTEGER NOT NULL,
                    from_user_id INTEGER,
                    from_full_name VARCHAR(160),
                    from_department VARCHAR(40),
                    to_user_id INTEGER,
                    to_full_name VARCHAR(160),
                    to_department VARCHAR(40),
                    comment_text TEXT NOT NULL,
                    is_read BOOLEAN NOT NULL DEFAULT 0,
                    read_by_user_id INTEGER,
                    read_on DATETIME,
                    created_on DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    updated_on DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY(potential_entry_id) REFERENCES potential_entry (id) ON DELETE CASCADE,
                    FOREIGN KEY(from_user_id) REFERENCES app_user (id),
                    FOREIGN KEY(to_user_id) REFERENCES app_user (id),
                    FOREIGN KEY(read_by_user_id) REFERENCES app_user (id)
                )
            """))
            db.session.execute(text("""
                INSERT INTO potential_entry_note_mention (
                    id, note_id, related_entity_type, related_entity_id, potential_entry_id,
                    from_user_id, from_full_name, from_department,
                    to_user_id, to_full_name, to_department, comment_text,
                    is_read, read_by_user_id, read_on, created_on, updated_on
                )
                SELECT
                    id, note_id, related_entity_type, related_entity_id, potential_entry_id,
                    from_user_id, from_full_name, from_department,
                    to_user_id, to_full_name, to_department, comment_text,
                    is_read, read_by_user_id, read_on, created_on, updated_on
                FROM potential_entry_note_mention_old
            """))
            db.session.execute(text("DROP TABLE potential_entry_note_mention_old"))
            db.session.execute(text("PRAGMA foreign_keys=ON"))
        db.session.execute(text("CREATE INDEX IF NOT EXISTS ix_potential_entry_note_mention_to_read ON potential_entry_note_mention (to_user_id, is_read)"))
        db.session.execute(text("CREATE INDEX IF NOT EXISTS ix_potential_entry_note_mention_entry ON potential_entry_note_mention (potential_entry_id)"))
        db.session.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS uq_potential_note_recipient ON potential_entry_note_mention (note_id, to_user_id)"))
        db.session.commit()
        potential_entry_draft_columns = {
            "acceptance_status": "VARCHAR(40)",
            "title": "VARCHAR(120)",
            "seniority": "BOOLEAN NOT NULL DEFAULT 0",
            "acceptance_roles": "TEXT",
            "has_car": "VARCHAR(10)",
            "govt_id": "VARCHAR(500)",
            "started_in": "VARCHAR(4)",
            "full_address_google_maps": "VARCHAR(500)",
            "country": "VARCHAR(120)",
            "profile_picture": "VARCHAR(500)",
            "account_id": "VARCHAR(120)",
            "account_owner": "VARCHAR(160)",
            "account_owner_id": "VARCHAR(120)",
            "cv_review_interview_options": "TEXT",
            "interview_no_show": "BOOLEAN NOT NULL DEFAULT 0",
            "entry_added_in_sessions_pre_confirmation": "BOOLEAN NOT NULL DEFAULT 0",
            "reactivation_date": "VARCHAR(10)",
            "entry_accepted_notes_checked": "BOOLEAN NOT NULL DEFAULT 0",
            "entry_accepted_email_sent": "BOOLEAN NOT NULL DEFAULT 0",
            "entry_accepted_whatsapp_sent": "BOOLEAN NOT NULL DEFAULT 0",
            "entry_accepted_pre_confirmation_sent": "BOOLEAN NOT NULL DEFAULT 0",
            "onboarding_follow_up_choice": "VARCHAR(20)",
            "onboarding_confirm_notes_checked": "BOOLEAN NOT NULL DEFAULT 0",
            "onboarding_confirm_examiner_assigned": "BOOLEAN NOT NULL DEFAULT 0",
            "onboarding_turn_down_sessions_removed": "BOOLEAN NOT NULL DEFAULT 0",
            "onboarding_turn_down_trainer_notified": "BOOLEAN NOT NULL DEFAULT 0",
            "induction_session_status": "VARCHAR(20)",
            "exam_session_participation_statuses_pre_confirmed": "BOOLEAN NOT NULL DEFAULT 0",
        }
        for column_name, column_type in potential_entry_draft_columns.items():
            if potential_entry_columns and column_name not in potential_entry_columns:
                db.session.execute(text(f"ALTER TABLE potential_entry ADD COLUMN {column_name} {column_type}"))
                db.session.commit()
        journey_share_columns = {
            row[1] for row in db.session.execute(text("PRAGMA table_info(exam_session_journey_share)"))
        }
        if journey_share_columns:
            migrate_external_journey_audience()
            if "audience" not in journey_share_columns:
                db.session.execute(text("ALTER TABLE exam_session_journey_share ADD COLUMN audience TEXT NOT NULL DEFAULT 'institution'"))
            if "revoked_by" not in journey_share_columns:
                db.session.execute(text("ALTER TABLE exam_session_journey_share ADD COLUMN revoked_by VARCHAR(120)"))
            if "regenerated_at" not in journey_share_columns:
                db.session.execute(text("ALTER TABLE exam_session_journey_share ADD COLUMN regenerated_at DATETIME"))
            if "regenerated_by" not in journey_share_columns:
                db.session.execute(text("ALTER TABLE exam_session_journey_share ADD COLUMN regenerated_by VARCHAR(120)"))
            db.session.execute(text("UPDATE exam_session_journey_share SET audience = 'institution' WHERE audience IS NULL OR audience = ''"))
            db.session.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS uq_exam_session_journey_share_audience_idx ON exam_session_journey_share (exam_session_id, audience)"))
            db.session.commit()
        shipment_bundle_columns = {
            row[1] for row in db.session.execute(text("PRAGMA table_info(exam_session_shipment_bundle)"))
        }
        if shipment_bundle_columns:
            if "bundle_number" not in shipment_bundle_columns:
                db.session.execute(text("ALTER TABLE exam_session_shipment_bundle ADD COLUMN bundle_number VARCHAR(20)"))
            if "bundle_sequence" not in shipment_bundle_columns:
                db.session.execute(text("ALTER TABLE exam_session_shipment_bundle ADD COLUMN bundle_sequence INTEGER"))
            if "bundle_year" not in shipment_bundle_columns:
                db.session.execute(text("ALTER TABLE exam_session_shipment_bundle ADD COLUMN bundle_year INTEGER"))
            if "auto_managed" not in shipment_bundle_columns:
                db.session.execute(text("ALTER TABLE exam_session_shipment_bundle ADD COLUMN auto_managed BOOLEAN NOT NULL DEFAULT 0"))
            if "split_from_bundle_id" not in shipment_bundle_columns:
                db.session.execute(text("ALTER TABLE exam_session_shipment_bundle ADD COLUMN split_from_bundle_id INTEGER"))
            if "auto_split_at" not in shipment_bundle_columns:
                db.session.execute(text("ALTER TABLE exam_session_shipment_bundle ADD COLUMN auto_split_at DATETIME"))
            if "delivery_option" not in shipment_bundle_columns:
                db.session.execute(text("ALTER TABLE exam_session_shipment_bundle ADD COLUMN delivery_option VARCHAR(60) NOT NULL DEFAULT ''"))
            if "shipping_label_url" not in shipment_bundle_columns:
                db.session.execute(text("ALTER TABLE exam_session_shipment_bundle ADD COLUMN shipping_label_url VARCHAR(500)"))
            db.session.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS uq_shipment_bundle_number_idx ON exam_session_shipment_bundle (bundle_number)"))
            db.session.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS uq_shipment_bundle_year_sequence_idx ON exam_session_shipment_bundle (bundle_year, bundle_sequence)"))
            db.session.execute(text("CREATE INDEX IF NOT EXISTS ix_shipment_bundle_auto_supervisor_deadline ON exam_session_shipment_bundle (auto_managed, supervisor_staff_id, dispatch_due_at)"))
            db.session.commit()
            from app.routes import backfill_shipment_bundle_numbers
            backfill_shipment_bundle_numbers()
            db.session.commit()
        db.session.execute(
            text(
                """
                INSERT INTO intern_stage3_selection (member_id, status, year, created_on, updated_on)
                SELECT old.member_id, old.status, old.year, old.created_on, old.updated_on
                FROM intern_stage2_selection AS old
                WHERE old.status = 'With FUT'
                  AND NOT EXISTS (
                    SELECT 1
                    FROM intern_stage3_selection AS new
                    WHERE new.member_id = old.member_id
                      AND new.year = old.year
                  )
                """
            )
        )
        db.session.execute(
            text(
                """
                UPDATE intern_stage3_selection
                SET status = 'With FUT'
                WHERE EXISTS (
                    SELECT 1
                    FROM intern_stage2_selection AS old
                    WHERE old.member_id = intern_stage3_selection.member_id
                      AND old.year = intern_stage3_selection.year
                      AND old.status = 'With FUT'
                )
                """
            )
        )
        db.session.execute(text("DELETE FROM intern_stage2_selection WHERE status = 'With FUT'"))
        db.session.commit()
        db.session.execute(
            text(
                """
                INSERT INTO intern_stage3_selection (member_id, status, year, created_on, updated_on)
                SELECT
                    fut.member_id,
                    CASE
                        WHEN SUM(CASE WHEN fut.status != 'completed' THEN 1 ELSE 0 END) = 0 THEN 'Completed'
                        ELSE 'With FUT'
                    END AS status,
                    fut.year,
                    MIN(fut.created_on),
                    MAX(fut.updated_on)
                FROM intern_stage_fut_selection AS fut
                GROUP BY fut.member_id, fut.year
                HAVING NOT EXISTS (
                    SELECT 1
                    FROM intern_stage3_selection AS stage_2
                    WHERE stage_2.member_id = fut.member_id
                      AND stage_2.year = fut.year
                )
                """
            )
        )
        db.session.execute(
            text(
                """
                UPDATE intern_stage3_selection
                SET status = (
                    SELECT
                        CASE
                            WHEN SUM(CASE WHEN fut.status != 'completed' THEN 1 ELSE 0 END) = 0 THEN 'Completed'
                            ELSE 'With FUT'
                        END
                    FROM intern_stage_fut_selection AS fut
                    WHERE fut.member_id = intern_stage3_selection.member_id
                      AND fut.year = intern_stage3_selection.year
                )
                WHERE EXISTS (
                    SELECT 1
                    FROM intern_stage_fut_selection AS fut
                    WHERE fut.member_id = intern_stage3_selection.member_id
                      AND fut.year = intern_stage3_selection.year
                )
                """
            )
        )
        db.session.commit()
        for table_name in (
            "intern_stage_remote_training_selection",
            "intern_stage2_selection",
            "intern_stage3_selection",
        ):
            db.session.execute(text(f"UPDATE {table_name} SET status = 'Completed' WHERE status = 'Certified'"))
        db.session.commit()
        existing_columns = {
            row[1] for row in db.session.execute(text("PRAGMA table_info(academic_staff)"))
        }
        if "location_point" not in existing_columns:
            db.session.execute(text("ALTER TABLE academic_staff ADD COLUMN location_point VARCHAR(500)"))
            db.session.commit()
        if "govt_id" not in existing_columns:
            db.session.execute(text("ALTER TABLE academic_staff ADD COLUMN govt_id VARCHAR(500)"))
            db.session.commit()
        if "started_in" not in existing_columns:
            db.session.execute(text("ALTER TABLE academic_staff ADD COLUMN started_in VARCHAR(4)"))
            db.session.commit()
        if "full_address_google_maps" not in existing_columns:
            db.session.execute(text("ALTER TABLE academic_staff ADD COLUMN full_address_google_maps VARCHAR(500)"))
            db.session.commit()
        if "seniority" not in existing_columns:
            db.session.execute(text("ALTER TABLE academic_staff ADD COLUMN seniority BOOLEAN NOT NULL DEFAULT 0"))
            db.session.commit()
        if "id_issued" not in existing_columns:
            db.session.execute(text("ALTER TABLE academic_staff ADD COLUMN id_issued BOOLEAN NOT NULL DEFAULT 0"))
            db.session.commit()
        if "fut_checked" not in existing_columns:
            db.session.execute(text("ALTER TABLE academic_staff ADD COLUMN fut_checked BOOLEAN NOT NULL DEFAULT 0"))
            db.session.commit()
        if "meeting_fut_checked" not in existing_columns:
            db.session.execute(text("ALTER TABLE academic_staff ADD COLUMN meeting_fut_checked BOOLEAN NOT NULL DEFAULT 0"))
            db.session.commit()
        if "profile_picture" not in existing_columns:
            db.session.execute(text("ALTER TABLE academic_staff ADD COLUMN profile_picture VARCHAR(500)"))
            db.session.commit()
        if "dietary_requirements" not in existing_columns:
            db.session.execute(text("ALTER TABLE academic_staff ADD COLUMN dietary_requirements VARCHAR(500)"))
            db.session.commit()
        if "title" not in existing_columns:
            db.session.execute(text("ALTER TABLE academic_staff ADD COLUMN title VARCHAR(120)"))
            db.session.commit()
        potential_columns = {
            row[1] for row in db.session.execute(text("PRAGMA table_info(potential_entry)"))
        }
        if potential_columns and "interview" not in potential_columns:
            db.session.execute(text("ALTER TABLE potential_entry ADD COLUMN interview TEXT"))
            db.session.commit()
        if potential_columns and "is_rejected" not in potential_columns:
            db.session.execute(text("ALTER TABLE potential_entry ADD COLUMN is_rejected BOOLEAN NOT NULL DEFAULT 0"))
            db.session.commit()
        if potential_columns and "rejected_on" not in potential_columns:
            db.session.execute(text("ALTER TABLE potential_entry ADD COLUMN rejected_on DATETIME"))
            db.session.commit()
        if potential_columns and "interview_date" not in potential_columns:
            db.session.execute(text("ALTER TABLE potential_entry ADD COLUMN interview_date VARCHAR(10)"))
            db.session.commit()
        if potential_columns and "interview_time" not in potential_columns:
            db.session.execute(text("ALTER TABLE potential_entry ADD COLUMN interview_time VARCHAR(8)"))
            db.session.commit()
        if potential_columns and "platform" not in potential_columns:
            db.session.execute(text("ALTER TABLE potential_entry ADD COLUMN platform VARCHAR(20)"))
            db.session.commit()
        if potential_columns and "interviewer" not in potential_columns:
            db.session.execute(text("ALTER TABLE potential_entry ADD COLUMN interviewer VARCHAR(220)"))
            db.session.commit()
        exam_session_columns = {
            row[1] for row in db.session.execute(text("PRAGMA table_info(exam_session)"))
        }
        if exam_session_columns and "exam_session_name" not in exam_session_columns:
            db.session.execute(
                text("ALTER TABLE exam_session ADD COLUMN exam_session_name VARCHAR(160) NOT NULL DEFAULT 'Untitled exam session'")
            )
            db.session.commit()
        if exam_session_columns and "exam_entry_slips_url" not in exam_session_columns:
            db.session.execute(text("ALTER TABLE exam_session ADD COLUMN exam_entry_slips_url VARCHAR(500)"))
            db.session.commit()
        for folder_column in ("session_pictures_folder_url", "absence_documentation_folder_url", "digitalised_exams_url"):
            if exam_session_columns and folder_column not in exam_session_columns:
                db.session.execute(text(f"ALTER TABLE exam_session ADD COLUMN {folder_column} VARCHAR(500)"))
                db.session.commit()
        schedule_folder_column_exists = bool(exam_session_columns and "schedule_folder_url" in exam_session_columns)
        if exam_session_columns and not schedule_folder_column_exists:
            db.session.execute(text("ALTER TABLE exam_session ADD COLUMN schedule_folder_url VARCHAR(500)"))
            db.session.commit()
            schedule_folder_column_exists = True
        if schedule_folder_column_exists:
            db.session.execute(text("CREATE TABLE IF NOT EXISTS schema_cleanup_marker (cleanup_key VARCHAR(120) PRIMARY KEY)"))
            schedule_folder_cleanup_key = "clear_auto_prefilled_schedule_folder_url"
            schedule_folder_cleanup_done = db.session.execute(
                text("SELECT cleanup_key FROM schema_cleanup_marker WHERE cleanup_key = :cleanup_key"),
                {"cleanup_key": schedule_folder_cleanup_key},
            ).first()
            if not schedule_folder_cleanup_done:
                db.session.execute(text("UPDATE exam_session SET schedule_folder_url = NULL WHERE schedule_folder_url IS NOT NULL AND schedule_folder_url != ''"))
                db.session.execute(
                    text("INSERT INTO schema_cleanup_marker (cleanup_key) VALUES (:cleanup_key)"),
                    {"cleanup_key": schedule_folder_cleanup_key},
                )
                db.session.commit()
        if exam_session_columns and "category" not in exam_session_columns:
            db.session.execute(text("ALTER TABLE exam_session ADD COLUMN category VARCHAR(80) NOT NULL DEFAULT ''"))
            if "exam_centre_type" in exam_session_columns:
                db.session.execute(text("UPDATE exam_session SET category = exam_centre_type WHERE category = ''"))
            db.session.commit()
        if exam_session_columns and "rsg_enabled" not in exam_session_columns:
            db.session.execute(text("ALTER TABLE exam_session ADD COLUMN rsg_enabled BOOLEAN NOT NULL DEFAULT 0"))
            db.session.commit()
        if exam_session_columns and "pen_enabled" not in exam_session_columns:
            db.session.execute(text("ALTER TABLE exam_session ADD COLUMN pen_enabled BOOLEAN NOT NULL DEFAULT 0"))
            db.session.commit()
        if exam_session_columns and "pst_enabled" not in exam_session_columns:
            db.session.execute(text("ALTER TABLE exam_session ADD COLUMN pst_enabled BOOLEAN NOT NULL DEFAULT 0"))
            db.session.commit()
        if exam_session_columns and "minimum_candidates_required" not in exam_session_columns:
            db.session.execute(text("ALTER TABLE exam_session ADD COLUMN minimum_candidates_required INTEGER NOT NULL DEFAULT 30"))
            db.session.commit()
        if exam_session_columns and "date_confirmation_status" not in exam_session_columns:
            db.session.execute(text("ALTER TABLE exam_session ADD COLUMN date_confirmation_status VARCHAR(40) NOT NULL DEFAULT 'Pending'"))
            db.session.commit()
        if exam_session_columns and "exam_session_organised_by" not in exam_session_columns:
            db.session.execute(text("ALTER TABLE exam_session ADD COLUMN exam_session_organised_by VARCHAR(40) NOT NULL DEFAULT 'the exam centre'"))
            db.session.commit()
        if exam_session_columns and "contact_points" not in exam_session_columns:
            db.session.execute(text("ALTER TABLE exam_session ADD COLUMN contact_points TEXT NOT NULL DEFAULT '[]'"))
            db.session.commit()
        if exam_session_columns and "considerations" not in exam_session_columns:
            db.session.execute(text("ALTER TABLE exam_session ADD COLUMN considerations TEXT NOT NULL DEFAULT ''"))
            db.session.commit()
        if exam_session_columns and "concat_session_ids" not in exam_session_columns:
            db.session.execute(text("ALTER TABLE exam_session ADD COLUMN concat_session_ids TEXT NOT NULL DEFAULT '[]'"))
            db.session.commit()
        if exam_session_columns and "unified_candidate_total" not in exam_session_columns:
            db.session.execute(text("ALTER TABLE exam_session ADD COLUMN unified_candidate_total INTEGER"))
            db.session.commit()
        if exam_session_columns and "rsg_enabled" in exam_session_columns:
            db.session.execute(text("UPDATE exam_session SET rsg_enabled = 0 WHERE format = 'Online' AND rsg_enabled = 1"))
            db.session.commit()
        if exam_session_columns and "full_address_google_maps" not in exam_session_columns:
            db.session.execute(text("ALTER TABLE exam_session ADD COLUMN full_address_google_maps VARCHAR(500)"))
            db.session.commit()
        if exam_session_columns and "city" not in exam_session_columns:
            db.session.execute(text("ALTER TABLE exam_session ADD COLUMN city VARCHAR(120)"))
            db.session.commit()
        if exam_session_columns and "province" not in exam_session_columns:
            db.session.execute(text("ALTER TABLE exam_session ADD COLUMN province VARCHAR(120)"))
            db.session.commit()
        if exam_session_columns and "shifts" not in exam_session_columns:
            db.session.execute(text("ALTER TABLE exam_session ADD COLUMN shifts VARCHAR(80) NOT NULL DEFAULT ''"))
            db.session.commit()
        if exam_session_columns and "shifts" in exam_session_columns:
            db.session.execute(text("UPDATE exam_session SET shifts = replace(shifts, 'Night', 'Evening') WHERE shifts LIKE '%Night%'"))
            db.session.commit()
        if exam_session_columns and "non_available_member_ids" not in exam_session_columns:
            db.session.execute(text("ALTER TABLE exam_session ADD COLUMN non_available_member_ids TEXT NOT NULL DEFAULT '[]'"))
            db.session.commit()
        if exam_session_columns and "emergency_contact_required" not in exam_session_columns:
            db.session.execute(text("ALTER TABLE exam_session ADD COLUMN emergency_contact_required BOOLEAN NOT NULL DEFAULT 0"))
            db.session.commit()
        if exam_session_columns and "emergency_contact_not_required" not in exam_session_columns:
            db.session.execute(text("ALTER TABLE exam_session ADD COLUMN emergency_contact_not_required BOOLEAN NOT NULL DEFAULT 0"))
            db.session.commit()
        if exam_session_columns and "emergency_contact_member_id" not in exam_session_columns:
            db.session.execute(text("ALTER TABLE exam_session ADD COLUMN emergency_contact_member_id INTEGER"))
            db.session.commit()
        if exam_session_columns and "emergency_contact_participation_status" not in exam_session_columns:
            db.session.execute(text("ALTER TABLE exam_session ADD COLUMN emergency_contact_participation_status VARCHAR(40) NOT NULL DEFAULT 'Pending'"))
            db.session.commit()
        if exam_session_columns and "emergency_contact_start_time" not in exam_session_columns:
            db.session.execute(text("ALTER TABLE exam_session ADD COLUMN emergency_contact_start_time VARCHAR(5)"))
            db.session.commit()
        if exam_session_columns and "emergency_contact_end_time" not in exam_session_columns:
            db.session.execute(text("ALTER TABLE exam_session ADD COLUMN emergency_contact_end_time VARCHAR(5)"))
            db.session.commit()
        if exam_session_columns and "emergency_contact_additional_contacts" not in exam_session_columns:
            db.session.execute(text("ALTER TABLE exam_session ADD COLUMN emergency_contact_additional_contacts TEXT NOT NULL DEFAULT '[]'"))
            db.session.commit()
        if exam_session_columns and "emergency_contact_status_due_at" not in exam_session_columns:
            db.session.execute(text("ALTER TABLE exam_session ADD COLUMN emergency_contact_status_due_at DATE"))
            db.session.commit()
        if exam_session_columns and "emergency_contact_status_due_stage" not in exam_session_columns:
            db.session.execute(text("ALTER TABLE exam_session ADD COLUMN emergency_contact_status_due_stage VARCHAR(40)"))
            db.session.commit()
        if exam_session_columns and "emergency_contact_status_due_started_at" not in exam_session_columns:
            db.session.execute(text("ALTER TABLE exam_session ADD COLUMN emergency_contact_status_due_started_at DATETIME"))
            db.session.commit()
        if exam_session_columns and "exam_centre_contact_reminders_sent" not in exam_session_columns:
            db.session.execute(text("ALTER TABLE exam_session ADD COLUMN exam_centre_contact_reminders_sent TEXT NOT NULL DEFAULT '[]'"))
            db.session.commit()
        for reminder_column in ("exam_centre_whatsapp_reminder_sent", "exam_centre_email_reminder_sent"):
            if exam_session_columns and reminder_column not in exam_session_columns:
                db.session.execute(text(f"ALTER TABLE exam_session ADD COLUMN {reminder_column} BOOLEAN NOT NULL DEFAULT 0"))
                db.session.commit()
        if exam_session_columns and "emergency_contact_final_confirmation_sent" not in exam_session_columns:
            db.session.execute(text("ALTER TABLE exam_session ADD COLUMN emergency_contact_final_confirmation_sent BOOLEAN NOT NULL DEFAULT 0"))
            db.session.commit()
        if exam_session_columns and "emergency_contact_role_check_verified" not in exam_session_columns:
            db.session.execute(text("ALTER TABLE exam_session ADD COLUMN emergency_contact_role_check_verified BOOLEAN NOT NULL DEFAULT 0"))
            db.session.commit()
        if exam_session_columns and "monthly_registrations_closed" not in exam_session_columns:
            db.session.execute(text("ALTER TABLE exam_session ADD COLUMN monthly_registrations_closed BOOLEAN NOT NULL DEFAULT 0"))
            db.session.commit()
        if exam_session_columns and "monthly_registrations_closed_at" not in exam_session_columns:
            db.session.execute(text("ALTER TABLE exam_session ADD COLUMN monthly_registrations_closed_at DATETIME"))
            db.session.commit()
        if exam_session_columns and "package_label_verification_status" not in exam_session_columns:
            db.session.execute(text("ALTER TABLE exam_session ADD COLUMN package_label_verification_status VARCHAR(30) NOT NULL DEFAULT 'not_started'"))
            db.session.commit()
        if exam_session_columns and "package_label_verification_updated_at" not in exam_session_columns:
            db.session.execute(text("ALTER TABLE exam_session ADD COLUMN package_label_verification_updated_at DATETIME"))
            db.session.commit()
        if exam_session_columns and "package_label_verification_updated_by" not in exam_session_columns:
            db.session.execute(text("ALTER TABLE exam_session ADD COLUMN package_label_verification_updated_by VARCHAR(120)"))
            db.session.commit()
        if exam_session_columns and "package_label_printing_status" not in exam_session_columns:
            db.session.execute(text("ALTER TABLE exam_session ADD COLUMN package_label_printing_status VARCHAR(30) NOT NULL DEFAULT 'not_started'"))
            db.session.commit()
        if exam_session_columns and "package_label_printing_updated_at" not in exam_session_columns:
            db.session.execute(text("ALTER TABLE exam_session ADD COLUMN package_label_printing_updated_at DATETIME"))
            db.session.commit()
        if exam_session_columns and "package_label_printing_updated_by" not in exam_session_columns:
            db.session.execute(text("ALTER TABLE exam_session ADD COLUMN package_label_printing_updated_by VARCHAR(120)"))
            db.session.commit()
        if exam_session_columns and "room_package_sealing_status" not in exam_session_columns:
            db.session.execute(text("ALTER TABLE exam_session ADD COLUMN room_package_sealing_status VARCHAR(30) NOT NULL DEFAULT 'not_started'"))
            db.session.commit()
        if exam_session_columns and "room_package_sealing_updated_at" not in exam_session_columns:
            db.session.execute(text("ALTER TABLE exam_session ADD COLUMN room_package_sealing_updated_at DATETIME"))
            db.session.commit()
        if exam_session_columns and "room_package_sealing_updated_by" not in exam_session_columns:
            db.session.execute(text("ALTER TABLE exam_session ADD COLUMN room_package_sealing_updated_by VARCHAR(120)"))
            db.session.commit()
        if exam_session_columns and "return_packages_status" not in exam_session_columns:
            db.session.execute(text("ALTER TABLE exam_session ADD COLUMN return_packages_status VARCHAR(30) NOT NULL DEFAULT 'not_started'"))
            db.session.commit()
        if exam_session_columns and "return_packages_updated_at" not in exam_session_columns:
            db.session.execute(text("ALTER TABLE exam_session ADD COLUMN return_packages_updated_at DATETIME"))
            db.session.commit()
        if exam_session_columns and "return_packages_updated_by" not in exam_session_columns:
            db.session.execute(text("ALTER TABLE exam_session ADD COLUMN return_packages_updated_by VARCHAR(120)"))
            db.session.commit()
        if exam_session_columns and "staff_member_ids_status" not in exam_session_columns:
            db.session.execute(text("ALTER TABLE exam_session ADD COLUMN staff_member_ids_status VARCHAR(30) NOT NULL DEFAULT 'not_started'"))
            db.session.commit()
        if exam_session_columns and "staff_member_ids_updated_at" not in exam_session_columns:
            db.session.execute(text("ALTER TABLE exam_session ADD COLUMN staff_member_ids_updated_at DATETIME"))
            db.session.commit()
        if exam_session_columns and "staff_member_ids_updated_by" not in exam_session_columns:
            db.session.execute(text("ALTER TABLE exam_session ADD COLUMN staff_member_ids_updated_by VARCHAR(120)"))
            db.session.commit()
        if exam_session_columns and "staff_member_ids_snapshot" not in exam_session_columns:
            db.session.execute(text("ALTER TABLE exam_session ADD COLUMN staff_member_ids_snapshot TEXT NOT NULL DEFAULT '[]'"))
            db.session.commit()
        if exam_session_columns and "inclusion_final_items_status" not in exam_session_columns:
            db.session.execute(text("ALTER TABLE exam_session ADD COLUMN inclusion_final_items_status VARCHAR(30) NOT NULL DEFAULT 'not_started'"))
            db.session.commit()
        if exam_session_columns and "inclusion_final_items_updated_at" not in exam_session_columns:
            db.session.execute(text("ALTER TABLE exam_session ADD COLUMN inclusion_final_items_updated_at DATETIME"))
            db.session.commit()
        if exam_session_columns and "inclusion_final_items_updated_by" not in exam_session_columns:
            db.session.execute(text("ALTER TABLE exam_session ADD COLUMN inclusion_final_items_updated_by VARCHAR(120)"))
            db.session.commit()
        if exam_session_columns and "session_box_sealing_status" not in exam_session_columns:
            db.session.execute(text("ALTER TABLE exam_session ADD COLUMN session_box_sealing_status VARCHAR(30) NOT NULL DEFAULT 'not_started'"))
            db.session.commit()
        if exam_session_columns and "session_box_sealing_updated_at" not in exam_session_columns:
            db.session.execute(text("ALTER TABLE exam_session ADD COLUMN session_box_sealing_updated_at DATETIME"))
            db.session.commit()
        if exam_session_columns and "session_box_sealing_updated_by" not in exam_session_columns:
            db.session.execute(text("ALTER TABLE exam_session ADD COLUMN session_box_sealing_updated_by VARCHAR(120)"))
            db.session.commit()
        if exam_session_columns and "status" in exam_session_columns:
            db.session.execute(text("UPDATE exam_session SET status = 'Pending' WHERE status IN ('Active', 'Inactive')"))
            db.session.commit()
        supervisor_assignment_columns = {
            row[1] for row in db.session.execute(text("PRAGMA table_info(exam_session_supervisor_assignment)"))
        }
        if supervisor_assignment_columns and "participation_status" in supervisor_assignment_columns:
            db.session.execute(
                text("UPDATE exam_session_supervisor_assignment SET participation_status = 'Pre-confirmation sent' WHERE participation_status = 'Sent'")
            )
            db.session.commit()
        if supervisor_assignment_columns and "km" not in supervisor_assignment_columns:
            db.session.execute(text("ALTER TABLE exam_session_supervisor_assignment ADD COLUMN km INTEGER"))
            db.session.commit()
        if supervisor_assignment_columns and "start_time" not in supervisor_assignment_columns:
            db.session.execute(text("ALTER TABLE exam_session_supervisor_assignment ADD COLUMN start_time VARCHAR(5)"))
            db.session.commit()
        if supervisor_assignment_columns and "end_time" not in supervisor_assignment_columns:
            db.session.execute(text("ALTER TABLE exam_session_supervisor_assignment ADD COLUMN end_time VARCHAR(5)"))
            db.session.commit()
        if supervisor_assignment_columns and "time_ranges" not in supervisor_assignment_columns:
            db.session.execute(text("ALTER TABLE exam_session_supervisor_assignment ADD COLUMN time_ranges TEXT"))
            db.session.commit()
        if supervisor_assignment_columns and "potential_entry_id" not in supervisor_assignment_columns:
            db.session.execute(text("ALTER TABLE exam_session_supervisor_assignment ADD COLUMN potential_entry_id INTEGER"))
            db.session.commit()
        if supervisor_assignment_columns and "is_remote" not in supervisor_assignment_columns:
            db.session.execute(text("ALTER TABLE exam_session_supervisor_assignment ADD COLUMN is_remote BOOLEAN NOT NULL DEFAULT 0"))
            db.session.commit()
        from app.staffing_rules import normalize_existing_online_supervisors
        normalize_existing_online_supervisors()
        for column_name in ("role_fee", "device_dep", "commuting", "fuel", "vehicle_dep", "seniority_fee"):
            if supervisor_assignment_columns and column_name not in supervisor_assignment_columns:
                db.session.execute(text(f"ALTER TABLE exam_session_supervisor_assignment ADD COLUMN {column_name} VARCHAR(80)"))
                db.session.commit()
        supervisor_fee_columns = {
            "role_fee_currency": "VARCHAR(3)",
            "role_fee_base_value": "VARCHAR(40)",
            "role_fee_unit": "VARCHAR(30)",
            "role_fee_last_calculated_on": "DATETIME",
            "role_fee_last_recalculated_on": "DATETIME",
        }
        for column_name, column_type in supervisor_fee_columns.items():
            if supervisor_assignment_columns and column_name not in supervisor_assignment_columns:
                db.session.execute(text(f"ALTER TABLE exam_session_supervisor_assignment ADD COLUMN {column_name} {column_type}"))
                db.session.commit()
        examiner_assignment_columns = {
            row[1] for row in db.session.execute(text("PRAGMA table_info(exam_session_examiner_assignment)"))
        }
        if examiner_assignment_columns and "participation_status" in examiner_assignment_columns:
            db.session.execute(
                text("UPDATE exam_session_examiner_assignment SET participation_status = 'Pre-confirmation sent' WHERE participation_status = 'Sent'")
            )
            db.session.commit()
        if examiner_assignment_columns and "potential_entry_id" not in examiner_assignment_columns:
            db.session.execute(text("ALTER TABLE exam_session_examiner_assignment ADD COLUMN potential_entry_id INTEGER"))
            db.session.commit()
        for column_name, column_type in supervisor_fee_columns.items():
            if examiner_assignment_columns and column_name not in examiner_assignment_columns:
                db.session.execute(text(f"ALTER TABLE exam_session_examiner_assignment ADD COLUMN {column_name} {column_type}"))
                db.session.commit()
        intern_assignment_columns = {
            row[1] for row in db.session.execute(text("PRAGMA table_info(exam_session_intern_assignment)"))
        }
        if intern_assignment_columns and "participation_status" in intern_assignment_columns:
            db.session.execute(
                text("UPDATE exam_session_intern_assignment SET participation_status = 'Pre-confirmation sent' WHERE participation_status = 'Sent'")
            )
            db.session.commit()
        if intern_assignment_columns and "potential_entry_id" not in intern_assignment_columns:
            db.session.execute(text("ALTER TABLE exam_session_intern_assignment ADD COLUMN potential_entry_id INTEGER"))
            db.session.commit()
        for column_name, column_type in supervisor_fee_columns.items():
            if intern_assignment_columns and column_name not in intern_assignment_columns:
                db.session.execute(text(f"ALTER TABLE exam_session_intern_assignment ADD COLUMN {column_name} {column_type}"))
                db.session.commit()
        device_dep_columns = {
            "logistics_enabled": "BOOLEAN DEFAULT 0 NOT NULL",
            "manual_fee_override": "BOOLEAN DEFAULT 0 NOT NULL",
            "device_dep_currency": "VARCHAR(3)",
            "device_dep_base_value": "VARCHAR(40)",
            "device_dep_unit": "VARCHAR(30)",
            "device_dep_last_calculated_on": "DATETIME",
            "device_dep_last_recalculated_on": "DATETIME",
            "commuting_currency": "VARCHAR(3)",
            "commuting_base_value": "VARCHAR(40)",
            "commuting_unit": "VARCHAR(30)",
            "commuting_last_calculated_on": "DATETIME",
            "commuting_last_recalculated_on": "DATETIME",
            "fuel_enabled": "BOOLEAN DEFAULT 0 NOT NULL",
            "fuel_currency": "VARCHAR(3)",
            "fuel_base_value": "VARCHAR(40)",
            "fuel_unit": "VARCHAR(30)",
            "fuel_last_calculated_on": "DATETIME",
            "fuel_last_recalculated_on": "DATETIME",
            "vehicle_dep_currency": "VARCHAR(3)",
            "vehicle_dep_base_value": "VARCHAR(40)",
            "vehicle_dep_unit": "VARCHAR(30)",
            "vehicle_dep_last_calculated_on": "DATETIME",
            "vehicle_dep_last_recalculated_on": "DATETIME",
            "seniority_applied": "BOOLEAN DEFAULT 0 NOT NULL",
            "seniority_percentage": "VARCHAR(10)",
            "seniority_currency": "VARCHAR(3)",
            "seniority_last_calculated_on": "DATETIME",
            "seniority_last_recalculated_on": "DATETIME",
            "fee_frozen_on": "DATETIME",
            "fee_frozen_status": "VARCHAR(20)",
            "logistics_type": "VARCHAR(40) DEFAULT 'Does not apply' NOT NULL",
            "is_shipment_recipient": "BOOLEAN DEFAULT 0 NOT NULL",
        }
        assignment_tables = (
            "exam_session_supervisor_assignment",
            "exam_session_examiner_assignment",
            "exam_session_intern_assignment",
        )
        for table_name in assignment_tables:
            table_columns = {
                row[1] for row in db.session.execute(text(f"PRAGMA table_info({table_name})"))
            }
            migrate_legacy_logistics = bool(table_columns and 'logistics_type' not in table_columns
                and table_name != 'exam_session_intern_assignment')
            for column_name, column_type in device_dep_columns.items():
                if table_columns and column_name not in table_columns:
                    db.session.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {column_name} {column_type}"))
                    db.session.commit()
                    table_columns.add(column_name)
            if table_columns and "staffing_status_due_at" not in table_columns:
                db.session.execute(text(f"ALTER TABLE {table_name} ADD COLUMN staffing_status_due_at DATE"))
                db.session.commit()
                table_columns.add("staffing_status_due_at")
            if table_columns and "staffing_status_due_stage" not in table_columns:
                db.session.execute(text(f"ALTER TABLE {table_name} ADD COLUMN staffing_status_due_stage VARCHAR(40)"))
                db.session.commit()
                table_columns.add("staffing_status_due_stage")
            if table_columns and "staffing_status_due_started_at" not in table_columns:
                db.session.execute(text(f"ALTER TABLE {table_name} ADD COLUMN staffing_status_due_started_at DATETIME"))
                db.session.commit()
                table_columns.add("staffing_status_due_started_at")
            if table_columns and "final_confirmation_sent" not in table_columns:
                db.session.execute(text(f"ALTER TABLE {table_name} ADD COLUMN final_confirmation_sent BOOLEAN NOT NULL DEFAULT 0"))
                db.session.commit()
                table_columns.add("final_confirmation_sent")
            if table_columns and "staffing_role_check_verified" not in table_columns:
                db.session.execute(text(f"ALTER TABLE {table_name} ADD COLUMN staffing_role_check_verified BOOLEAN NOT NULL DEFAULT 0"))
                db.session.commit()
                table_columns.add("staffing_role_check_verified")
            # Backfill the old boolean only when introducing logistics_type.
            # Intern logistics_enabled signals assignment, not an Uber request.
            if migrate_legacy_logistics and "logistics_enabled" in table_columns:
                db.session.execute(
                    text(
                        f"UPDATE {table_name} "
                        "SET logistics_type = 'Uber' "
                        "WHERE logistics_enabled = 1 "
                        "AND (logistics_type IS NULL OR logistics_type = '' OR logistics_type = 'Does not apply')"
                    )
                )
                db.session.commit()
        staffing_control_columns = {
            row[1] for row in db.session.execute(text("PRAGMA table_info(exam_session_staffing_control)"))
        }
        if staffing_control_columns and "schedule_notification_confirmed" not in staffing_control_columns:
            db.session.execute(text("ALTER TABLE exam_session_staffing_control ADD COLUMN schedule_notification_confirmed BOOLEAN NOT NULL DEFAULT 0"))
            db.session.commit()
        logistics_concept_columns = {
            row[1] for row in db.session.execute(text("PRAGMA table_info(exam_session_logistics_concept)"))
        }
        if logistics_concept_columns and "provider_id" not in logistics_concept_columns:
            db.session.execute(text("ALTER TABLE exam_session_logistics_concept ADD COLUMN provider_id INTEGER"))
            db.session.commit()
            logistics_concept_columns.add("provider_id")
        logistics_columns = {
            row[1] for row in db.session.execute(text("PRAGMA table_info(exam_session_logistics)"))
        }
        if logistics_columns and "logistics_planned" not in logistics_columns:
            db.session.execute(text("ALTER TABLE exam_session_logistics ADD COLUMN logistics_planned BOOLEAN NOT NULL DEFAULT 0"))
            db.session.commit()
            logistics_columns.add("logistics_planned")
        if logistics_concept_columns and "provider_type_id" not in logistics_concept_columns:
            db.session.execute(text("ALTER TABLE exam_session_logistics_concept ADD COLUMN provider_type_id INTEGER"))
            db.session.execute(text("""
                UPDATE exam_session_logistics_concept
                SET provider_type_id = (
                    SELECT provider.provider_type_id
                    FROM provider
                    WHERE provider.id = exam_session_logistics_concept.provider_id
                )
                WHERE provider_id IS NOT NULL
            """))
            db.session.commit()
            logistics_concept_columns.add("provider_type_id")
        db.session.execute(text("""
            CREATE TABLE IF NOT EXISTS exam_session_logistics_concept_provider (
                id INTEGER PRIMARY KEY,
                logistics_concept_id INTEGER NOT NULL,
                provider_id INTEGER NOT NULL,
                created_on DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(logistics_concept_id) REFERENCES exam_session_logistics_concept (id),
                FOREIGN KEY(provider_id) REFERENCES provider (id),
                CONSTRAINT uq_logistics_concept_provider UNIQUE (logistics_concept_id, provider_id)
            )
        """))
        db.session.execute(text("CREATE INDEX IF NOT EXISTS ix_exam_session_logistics_concept_provider_logistics_concept_id ON exam_session_logistics_concept_provider (logistics_concept_id)"))
        db.session.execute(text("CREATE INDEX IF NOT EXISTS ix_exam_session_logistics_concept_provider_provider_id ON exam_session_logistics_concept_provider (provider_id)"))
        db.session.execute(text("""
            INSERT OR IGNORE INTO exam_session_logistics_concept_provider (logistics_concept_id, provider_id)
            SELECT id, provider_id
            FROM exam_session_logistics_concept
            WHERE provider_id IS NOT NULL
        """))
        db.session.execute(text("""
            CREATE TABLE IF NOT EXISTS exam_session_logistics_concept_staff_member (
                id INTEGER PRIMARY KEY,
                logistics_concept_id INTEGER NOT NULL,
                staff_member_id INTEGER NOT NULL,
                created_on DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(logistics_concept_id) REFERENCES exam_session_logistics_concept (id),
                FOREIGN KEY(staff_member_id) REFERENCES academic_staff (id),
                CONSTRAINT uq_logistics_concept_staff_member UNIQUE (logistics_concept_id, staff_member_id)
            )
        """))
        db.session.execute(text("CREATE INDEX IF NOT EXISTS ix_exam_session_logistics_concept_staff_member_logistics_concept_id ON exam_session_logistics_concept_staff_member (logistics_concept_id)"))
        db.session.execute(text("CREATE INDEX IF NOT EXISTS ix_exam_session_logistics_concept_staff_member_staff_member_id ON exam_session_logistics_concept_staff_member (staff_member_id)"))
        db.session.commit()
        provider_columns = {
            row[1] for row in db.session.execute(text("PRAGMA table_info(provider)"))
        }
        if provider_columns and "available_in_logistics" not in provider_columns:
            db.session.execute(text("ALTER TABLE provider ADD COLUMN available_in_logistics BOOLEAN NOT NULL DEFAULT 1"))
            db.session.commit()
        provider_optional_columns = {
            "email": "VARCHAR(254)",
            "telephone": "VARCHAR(80)",
            "whatsapp": "VARCHAR(80)",
            "website": "VARCHAR(300)",
            "instagram": "VARCHAR(120)",
            "linkedin": "VARCHAR(300)",
        }
        for column_name, column_type in provider_optional_columns.items():
            if provider_columns and column_name not in provider_columns:
                db.session.execute(text(f"ALTER TABLE provider ADD COLUMN {column_name} {column_type}"))
        db.session.commit()
        from app.schema_migrations import migrate_intern_logistics_defaults
        migrate_intern_logistics_defaults()
        from app.staff_logistics import migrate as migrate_staff_logistics
        migrate_staff_logistics()
        from app.shared_staff_report import discard_legacy_checks
        discard_legacy_checks()
        if not ExaminerCertificationYear.query.filter_by(year=2026).first():
            db.session.add(ExaminerCertificationYear(year=2026, is_archived=False))
            db.session.commit()
        if not SupervisorCertificationYear.query.filter_by(year=2026).first():
            db.session.add(SupervisorCertificationYear(year=2026, is_archived=False))
            db.session.commit()
        if not InternStageYear.query.filter_by(year=2026).first():
            db.session.add(InternStageYear(year=2026, is_archived=False))
            db.session.commit()
        if not ExamSessionYear.query.filter_by(year=2026).first():
            db.session.add(ExamSessionYear(year=2026, is_archived=False))
            db.session.commit()
        for role_name in ("Examiner", "RSG", "Supervisor", "Intern", "Emergency contact"):
            if not Role.query.filter_by(name=role_name).first():
                db.session.add(Role(name=role_name))
        db.session.commit()
        ProviderType.query.filter_by(is_system=True).update({"is_system": False})
        if not ProviderType.query.first():
            provider_type_names = [
                "Hotel",
                "AirBnb",
                "Booking.com",
                "Airline",
                "Bus",
                "BusBud",
                "BusPlus",
                "Car rental",
                "Restaurant",
            ]
            provider_type_colors = [f"provider-type-{index}" for index in range(12)]
            for index, type_name in enumerate(provider_type_names):
                db.session.add(
                    ProviderType(
                        name=type_name,
                        is_system=False,
                        color_key=provider_type_colors[index % len(provider_type_colors)],
                    )
                )
        db.session.commit()
        if StaffCertificationFutSelection.query.count() and not ExaminerCertificationFut1Selection.query.filter_by(year=2026).first():
            for selection in StaffCertificationFutSelection.query.all():
                db.session.add(
                    ExaminerCertificationFut1Selection(
                        member_id=selection.member_id,
                        option_name=selection.option_name,
                        status=selection.status,
                        year=2026,
                    )
                )
            db.session.commit()
        if StaffCertificationFut2Selection.query.count() and not ExaminerCertificationFut2Selection.query.filter_by(year=2026).first():
            for selection in StaffCertificationFut2Selection.query.all():
                db.session.add(
                    ExaminerCertificationFut2Selection(
                        member_id=selection.member_id,
                        option_name=selection.option_name,
                        status=selection.status,
                        year=2026,
                    )
                )
            db.session.commit()
        legacy_remote_training = ExaminerCertificationRemoteTrainingSelection.query.filter_by(status="Not initiated").all()
        if legacy_remote_training:
            for selection in legacy_remote_training:
                selection.status = "Pending"
            db.session.commit()
        for user in User.query.all():
            existing_permission_keys = {permission.menu_key for permission in user.menu_permissions}
            for menu_key in set(VALID_MENU_PERMISSION_KEYS) - existing_permission_keys:
                db.session.add(
                    UserMenuPermission(
                        user_id=user.id,
                        menu_key=menu_key,
                        can_view=bool(user.is_superadmin) if menu_key == "quality_control" else True,
                        can_edit=bool(user.is_superadmin) if menu_key == "quality_control" else True,
                    )
                )
        db.session.flush()
        users_edit_user_ids = {
            permission.user_id
            for permission in UserMenuPermission.query.filter_by(menu_key="users", can_edit=True).all()
        }
        if users_edit_user_ids:
            UserMenuPermission.query.filter(
                UserMenuPermission.user_id.in_(users_edit_user_ids)
            ).update(
                {UserMenuPermission.can_manage_permissions: True},
                synchronize_session=False,
            )
        active_superadmins = User.query.filter_by(is_superadmin=True, is_active=True).order_by(User.id.asc()).all()
        if active_superadmins:
            primary_superadmin = active_superadmins[0]
            if len(active_superadmins) > 1:
                for extra_superadmin in active_superadmins[1:]:
                    extra_superadmin.is_superadmin = False
        else:
            primary_superadmin = (
                User.query.filter_by(is_active=True, department="Admin").order_by(User.id.asc()).first()
                or User.query.filter_by(is_active=True).order_by(User.id.asc()).first()
                or User.query.order_by(User.id.asc()).first()
            )
            if primary_superadmin:
                primary_superadmin.is_superadmin = True
        deployed_superadmin = User.query.filter_by(email=DEPLOY_SUPERADMIN_EMAIL).first()
        if deployed_superadmin:
            deployed_superadmin.is_active = True
            deployed_superadmin.is_superadmin = True
            User.query.filter(User.id != deployed_superadmin.id).update(
                {User.is_superadmin: False},
                synchronize_session=False,
            )
        db.session.commit()
        from app.staffing_rules import normalize_existing_online_travel_fees
        normalize_existing_online_travel_fees()
        from app.staffing_rules import remove_existing_online_centre_examiners
        remove_existing_online_centre_examiners()
        from app.staffing_rules import normalize_online_supervisor_role_fees
        normalize_online_supervisor_role_fees()
        from app.staffing_rules import normalize_existing_interns
        normalize_existing_interns()
        from app.final_checks import initialize_existing_final_checks
        initialize_existing_final_checks()
        from app.process_timing import initialize_process_timing
        initialize_process_timing()
    app.config["QUALITY_CONTROL_TRACKING_READY"] = True
    with app.app_context():
        from app.certificate_issuance import seed_permissions
        seed_permissions()
    return app


def login_required(view):
    @wraps(view)
    def wrapped_view(**kwargs):
        if not g.user:
            return redirect(url_for("login"))
        return view(**kwargs)

    return wrapped_view


def validate_csrf():
    token = request.form.get("csrf_token")
    return token and token == session.get("csrf_token")
