import json
from datetime import date, datetime, timezone

from app import db
from sqlalchemy import event, text
from werkzeug.security import check_password_hash, generate_password_hash


USER_DEPARTMENTS = ("Admin", "Admissions", "Finance", "Logistics", "Management")
MENU_PERMISSIONS = (
    ("potential_entries", "Potential entries"),
    ("staff_members", "Staff members"),
    ("examiner_certification", "Examiner certification"),
    ("supervisor_certification", "Supervisor certification"),
    ("internship_stages", "Internship stages"),
    ("exam_session_planner", "Exam session planner"),
    ("pre_session_control_tower", "Onsite session control tower"),
    ("certificate_issuance", "Certificate issuance"),
    ("quality_control", "Quality control"),
    ("path_session_journey", "Path Session Journey"),
    ("monthly_exam_session_registrations", "Monthly exam session registrations"),
    ("staff_payments", "Staff payments"),
    ("finance_requests", "Finance requests"),
    ("fees", "Fees"),
    ("providers", "Providers"),
    ("users", "Users"),
)
VALID_MENU_PERMISSION_KEYS = tuple(key for key, _label in MENU_PERMISSIONS)
VALID_MENU_PERMISSION_KEY_SQL = ", ".join(f"'{key}'" for key in VALID_MENU_PERMISSION_KEYS)


class GoogleDriveDestination(db.Model):
    key = db.Column(db.String(100), primary_key=True)
    folder_id = db.Column(db.String(160), nullable=False)
    folder_name = db.Column(db.String(300), nullable=False)
    updated_by = db.Column(db.String(254), nullable=True)
    updated_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))


class GoogleDriveUpload(db.Model):
    file_id = db.Column(db.String(160), primary_key=True)
    payment_request_id = db.Column(db.Integer, db.ForeignKey("payment_request.id"), nullable=False, index=True)
    destination_key = db.Column(db.String(100), nullable=False)
    filename = db.Column(db.String(500), nullable=False)
    mime_type = db.Column(db.String(160), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    payment_request = db.relationship("PaymentRequest", backref=db.backref("drive_uploads", cascade="all, delete-orphan"))


class GoogleDriveInvoiceUpload(db.Model):
    file_id = db.Column(db.String(160), primary_key=True)
    billing_request_id = db.Column(db.Integer, db.ForeignKey("billing_request.id"), nullable=False, index=True)
    destination_key = db.Column(db.String(100), nullable=False)
    filename = db.Column(db.String(500), nullable=False)
    mime_type = db.Column(db.String(160), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    billing_request = db.relationship("BillingRequest", backref=db.backref("drive_uploads", cascade="all, delete-orphan"))


class GoogleDriveStaffInvoiceUpload(db.Model):
    __table_args__ = (db.Index("uq_staff_invoice_share_year", "share_id", "year", unique=True),)
    file_id = db.Column(db.String(160), primary_key=True)
    share_id = db.Column(db.Integer, db.ForeignKey("staff_exam_sessions_share.id"), nullable=False, index=True)
    year = db.Column(db.Integer, nullable=False, index=True)
    destination_key = db.Column(db.String(100), nullable=False)
    filename = db.Column(db.String(500), nullable=False)
    mime_type = db.Column(db.String(160), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))


class ReturnShippingLabel(db.Model):
    file_id = db.Column(db.String(160), primary_key=True)
    destination_key = db.Column(db.String(100), nullable=False)
    filename = db.Column(db.String(500), nullable=False)
    mime_type = db.Column(db.String(160), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))


class StaffIdDocument(db.Model):
    member_id = db.Column(db.Integer, db.ForeignKey("academic_staff.id"), primary_key=True)
    file_id = db.Column(db.String(160), nullable=False, unique=True)
    destination_key = db.Column(db.String(100), nullable=False)
    filename = db.Column(db.String(500), nullable=False)
    mime_type = db.Column(db.String(160), nullable=False)
    expiry_date = db.Column(db.Date, nullable=True)
    version = db.Column(db.Integer, nullable=False, default=1)
    __mapper_args__ = {"version_id_col": version}


class StaffInvoiceCancellationNotification(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    file_id = db.Column(db.String(160), nullable=False, unique=True)
    share_id = db.Column(db.Integer, db.ForeignKey("staff_exam_sessions_share.id"), nullable=False)
    member_id = db.Column(db.Integer, nullable=False)
    year = db.Column(db.Integer, nullable=False)
    filename = db.Column(db.String(500), nullable=False)
    recipient = db.Column(db.String(254), nullable=False)
    recipient_name = db.Column(db.String(254), nullable=False)
    status = db.Column(db.String(24), nullable=False, default="pending", index=True)
    gmail_message_id = db.Column(db.String(200), nullable=True)
    last_error = db.Column(db.String(250), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    sent_at = db.Column(db.DateTime(timezone=True), nullable=True)


class MarketingMaterialInfo(db.Model):
    external_hidden = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    id = db.Column(db.Integer, primary_key=True)
    session_id = db.Column(db.Integer, db.ForeignKey("exam_session.id", ondelete="CASCADE"), nullable=False, unique=True)
    exam_session = db.relationship("ExamSession", backref=db.backref("marketing_info", uselist=False, cascade="all, delete-orphan"))
    title = db.Column(db.String(200), nullable=False, default="")
    content = db.Column(db.Text, nullable=False, default="")
    updated_by = db.Column(db.String(254), nullable=True)
    updated_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))


class MarketingMaterialShare(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    token = db.Column(db.String(100), nullable=False, unique=True)
    enabled = db.Column(db.Boolean, nullable=False, default=True)


class AcademicStaff(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    status = db.Column(db.String(30), nullable=False, index=True)
    title = db.Column(db.String(120), nullable=True)
    full_name = db.Column(db.String(160), nullable=False, index=True)
    seniority = db.Column(db.Boolean, nullable=False, default=False)
    id_issued = db.Column(db.Boolean, nullable=False, default=False)
    fut_checked = db.Column(db.Boolean, nullable=False, default=False)
    meeting_fut_checked = db.Column(db.Boolean, nullable=False, default=False)
    roles = db.Column(db.String(200), nullable=False, default="")
    phone = db.Column(db.String(80), nullable=True)
    email = db.Column(db.String(160), nullable=True, index=True)
    has_car = db.Column(db.String(10), nullable=True, index=True)
    govt_id = db.Column(db.String(500), nullable=True)
    started_in = db.Column(db.String(4), nullable=True)
    full_address_google_maps = db.Column(db.String(500), nullable=True)
    street_name = db.Column(db.String(160), nullable=True)
    street_number = db.Column(db.String(40), nullable=True)
    city = db.Column(db.String(120), nullable=True, index=True)
    postcode = db.Column(db.String(40), nullable=True)
    province = db.Column(db.String(120), nullable=True, index=True)
    location_point = db.Column(db.String(500), nullable=True)
    country = db.Column(db.String(120), nullable=True, index=True)
    cv = db.Column(db.String(500), nullable=True)
    interview = db.Column(db.Text, nullable=True)
    account_id = db.Column(db.String(120), nullable=True, index=True)
    account_owner = db.Column(db.String(160), nullable=True, index=True)
    profile_picture = db.Column(db.String(500), nullable=True)
    dietary_requirements = db.Column(db.String(500), nullable=True)
    created_on = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_on = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    def roles_list(self):
        return [role.strip() for role in self.roles.split(",") if role.strip()]


class Role(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), nullable=False, unique=True, index=True)
    created_on = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_on = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )


class User(db.Model):
    __tablename__ = "app_user"
    __table_args__ = (
        db.CheckConstraint(
            "department IN ('Admin', 'Admissions', 'Finance', 'Logistics', 'Management')",
            name="ck_app_user_department",
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    full_name = db.Column(db.String(160), nullable=False)
    email = db.Column(db.String(160), nullable=False, unique=True, index=True)
    department = db.Column(db.String(40), nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    is_active = db.Column(db.Boolean, nullable=False, default=True, index=True)
    is_superadmin = db.Column(db.Boolean, nullable=False, default=False, index=True)
    can_only_be_edited_by_superadmin = db.Column(db.Boolean, nullable=False, default=False, index=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    def set_password(self, password):
        self.password_hash = generate_password_hash(password, method="pbkdf2:sha256")

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)


class TeamFeedback(db.Model):
    """One annual review, with independently versioned department contributions."""
    __table_args__ = (db.UniqueConstraint('user_id', 'year', name='uq_team_feedback_user_year'),)
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('app_user.id'), nullable=False, index=True)
    year = db.Column(db.Integer, nullable=False, index=True)
    user = db.relationship('User')
    parts = db.relationship('TeamFeedbackPart', cascade='all, delete-orphan', lazy='selectin')


class TeamFeedbackPart(db.Model):
    __table_args__ = (db.CheckConstraint("department IN ('ADMIN', 'MANAGEMENT')", name='ck_team_feedback_part_department'),)
    feedback_id = db.Column(db.Integer, db.ForeignKey('team_feedback.id'), primary_key=True)
    department = db.Column(db.String(20), primary_key=True)
    answers_json = db.Column(db.Text, nullable=False, default='{}')
    revision = db.Column(db.Integer, nullable=False, default=0)
    submitted_at = db.Column(db.DateTime(timezone=True), nullable=True)
    updated_at = db.Column(db.DateTime(timezone=True), nullable=True)
    updated_by = db.Column(db.String(160), nullable=False, default='')
    reopen_count = db.Column(db.Integer, nullable=False, default=0)
    reviewed_reopen_count = db.Column(db.Integer, nullable=False, default=0)
    __mapper_args__ = {'version_id_col': revision, 'version_id_generator': False}


class TeamFeedbackHistory(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    feedback_id = db.Column(db.Integer, db.ForeignKey('team_feedback.id'), nullable=False, index=True)
    department = db.Column(db.String(20), nullable=False)
    revision = db.Column(db.Integer, nullable=False)
    action = db.Column(db.String(24), nullable=False)
    answers_json = db.Column(db.Text, nullable=False)
    actor = db.Column(db.String(160), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))


class UserMenuPermission(db.Model):
    __table_args__ = (
        db.UniqueConstraint("user_id", "menu_key", name="uq_user_menu_permission_user_menu"),
        db.CheckConstraint(f"menu_key IN ({VALID_MENU_PERMISSION_KEY_SQL})", name="ck_user_menu_permission_menu_key"),
        db.CheckConstraint("(can_edit = 0 OR can_view = 1)", name="ck_user_menu_permission_edit_implies_view"),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("app_user.id"), nullable=False, index=True)
    menu_key = db.Column(db.String(80), nullable=False, index=True)
    can_view = db.Column(db.Boolean, nullable=False, default=False)
    can_edit = db.Column(db.Boolean, nullable=False, default=False)
    can_manage_permissions = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    user = db.relationship("User", backref=db.backref("menu_permissions", lazy=True, cascade="all, delete-orphan"))


def normalize_user_menu_permission(_mapper, _connection, target):
    if target.can_edit:
        target.can_view = True


event.listen(UserMenuPermission, "before_insert", normalize_user_menu_permission)
event.listen(UserMenuPermission, "before_update", normalize_user_menu_permission)


class Fee(db.Model):
    __table_args__ = (
        db.UniqueConstraint("fee_description", "currency", "unit_of_measure", "role_id", name="uq_fee_description_currency_unit_role"),
    )

    id = db.Column(db.Integer, primary_key=True)
    fee_description = db.Column(db.String(180), nullable=False, index=True)
    currency = db.Column(db.String(3), nullable=False, index=True)
    fee_value = db.Column(db.String(40), nullable=False)
    unit_of_measure = db.Column(db.String(30), nullable=False, index=True)
    role_id = db.Column(db.Integer, db.ForeignKey("role.id"), nullable=True, index=True)
    valid_through = db.Column(db.Text, nullable=False, default="[]")
    created_on = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_on = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    role = db.relationship("Role", backref=db.backref("fees", lazy=True))

    def valid_through_list(self):
        try:
            values = json.loads(self.valid_through or "[]")
        except (TypeError, json.JSONDecodeError):
            return []
        if not isinstance(values, list):
            return []
        return [value for value in values if isinstance(value, str)]


class ProviderType(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False, unique=True, index=True)
    is_system = db.Column(db.Boolean, nullable=False, default=False, index=True)
    color_key = db.Column(db.String(40), nullable=False, default="provider-type-0")
    created_on = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_on = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )


class Provider(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    provider_type_id = db.Column(db.Integer, db.ForeignKey("provider_type.id"), nullable=False, index=True)
    name = db.Column(db.String(180), nullable=False, index=True)
    full_address = db.Column(db.String(500), nullable=False)
    email = db.Column(db.String(254), nullable=True)
    telephone = db.Column(db.String(80), nullable=True)
    whatsapp = db.Column(db.String(80), nullable=True)
    website = db.Column(db.String(300), nullable=True)
    instagram = db.Column(db.String(120), nullable=True)
    linkedin = db.Column(db.String(300), nullable=True)
    experience_rating = db.Column(db.Integer, nullable=False, default=0)
    available_in_logistics = db.Column(db.Boolean, nullable=False, default=False, index=True)
    created_on = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_on = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    provider_type = db.relationship("ProviderType", backref=db.backref("providers", lazy=True))

    @property
    def display_label(self):
        provider_type_name = self.provider_type.name if self.provider_type else "Provider"
        return f"{self.name} — {provider_type_name}"


class ProviderHistory(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    provider_id = db.Column(db.Integer, db.ForeignKey("provider.id"), nullable=False, index=True)
    comment = db.Column(db.Text, nullable=False)
    created_by = db.Column(db.String(120), nullable=True)
    from_user_id = db.Column(db.Integer, db.ForeignKey("app_user.id"), nullable=True, index=True)
    from_full_name = db.Column(db.String(160), nullable=True)
    from_department = db.Column(db.String(40), nullable=True)
    to_user_id = db.Column(db.Integer, db.ForeignKey("app_user.id"), nullable=True, index=True)
    to_full_name = db.Column(db.String(160), nullable=True)
    to_department = db.Column(db.String(40), nullable=True)
    created_on = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_on = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    provider = db.relationship("Provider", backref=db.backref("history_entries", lazy=True, cascade="all, delete-orphan"))


class AnnualCertificationRecord(db.Model):
    __table_args__ = (
        db.UniqueConstraint("member_id", "certification_type", "year", name="uq_member_certification_year"),
    )

    id = db.Column(db.Integer, primary_key=True)
    member_id = db.Column(db.Integer, db.ForeignKey("academic_staff.id"), nullable=False, index=True)
    certification_type = db.Column(db.String(80), nullable=False, index=True)
    year = db.Column(db.Integer, nullable=False, index=True)
    created_by = db.Column(db.String(120), nullable=True)
    updated_by = db.Column(db.String(120), nullable=True)
    created_on = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_on = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    member = db.relationship("AcademicStaff", backref=db.backref("annual_certifications", lazy=True))


class AnnualMeetingRecord(db.Model):
    __table_args__ = (
        db.UniqueConstraint("member_id", "meeting_type", "year", name="uq_member_meeting_year"),
    )

    id = db.Column(db.Integer, primary_key=True)
    member_id = db.Column(db.Integer, db.ForeignKey("academic_staff.id"), nullable=False, index=True)
    meeting_type = db.Column(db.String(80), nullable=False, index=True)
    year = db.Column(db.Integer, nullable=False, index=True)
    created_by = db.Column(db.String(120), nullable=True)
    updated_by = db.Column(db.String(120), nullable=True)
    created_on = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_on = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    member = db.relationship("AcademicStaff", backref=db.backref("annual_meetings", lazy=True))


class StaffCertificationFutSelection(db.Model):
    __table_args__ = (
        db.UniqueConstraint("member_id", "option_name", name="uq_member_staff_fut_option"),
    )

    id = db.Column(db.Integer, primary_key=True)
    member_id = db.Column(db.Integer, db.ForeignKey("academic_staff.id"), nullable=False, index=True)
    option_name = db.Column(db.String(120), nullable=False, index=True)
    status = db.Column(db.String(20), nullable=False, default="pending", index=True)
    created_on = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_on = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    member = db.relationship("AcademicStaff", backref=db.backref("staff_fut_selections", lazy=True))


class StaffCertificationFut2Selection(db.Model):
    __table_args__ = (
        db.UniqueConstraint("member_id", "option_name", name="uq_member_staff_fut2_option"),
    )

    id = db.Column(db.Integer, primary_key=True)
    member_id = db.Column(db.Integer, db.ForeignKey("academic_staff.id"), nullable=False, index=True)
    option_name = db.Column(db.String(120), nullable=False, index=True)
    status = db.Column(db.String(20), nullable=False, default="pending", index=True)
    created_on = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_on = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    member = db.relationship("AcademicStaff", backref=db.backref("staff_fut2_selections", lazy=True))


class ExaminerCertificationYear(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    year = db.Column(db.Integer, nullable=False, unique=True, index=True)
    is_archived = db.Column(db.Boolean, nullable=False, default=False, index=True)
    created_on = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_on = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )


class CertificationYearConfiguration(db.Model):
    __table_args__ = (
        db.UniqueConstraint("module_key", "year", name="uq_certification_year_configuration_module_year"),
    )

    id = db.Column(db.Integer, primary_key=True)
    module_key = db.Column(db.String(40), nullable=False, index=True)
    year = db.Column(db.Integer, nullable=False, index=True)
    annual_meeting_date = db.Column(db.Date)
    annual_meeting_time = db.Column(db.Time)
    remote_training_start_date = db.Column(db.Date)
    remote_training_end_date = db.Column(db.Date)
    supervisor_guideline_url = db.Column(db.String(500), nullable=False, default="")
    supervisor_online_guideline_url = db.Column(db.String(500), nullable=False, default="")
    supervisor_online_centre_guideline_url = db.Column(db.String(500), nullable=False, default="")
    emergency_contact_guideline_url = db.Column(db.String(500), nullable=False, default="")
    remote_supervisor_guideline_url = db.Column(db.String(500), nullable=False, default="")
    backup_material_for_examiners_url = db.Column(db.String(500), nullable=False, default="")
    examiner_guideline_url = db.Column(db.String(500), nullable=False, default="")
    examiner_online_guideline_url = db.Column(db.String(500), nullable=False, default="")
    material_for_examiners_url = db.Column(db.String(500), nullable=False, default="")
    created_on = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_on = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )


class StaffMembersSettings(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    upcoming_induction_session_date = db.Column(db.Date)
    upcoming_induction_session_start_time = db.Column(db.Time)
    upcoming_induction_session_end_time = db.Column(db.Time)
    upcoming_induction_session_options = db.Column(db.Text)
    created_on = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_on = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )


class StaffPaymentSettings(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    next_payment_date = db.Column(db.Date)
    created_on = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_on = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )


class ExaminerCertificationFut1Selection(db.Model):
    __table_args__ = (
        db.UniqueConstraint("member_id", "option_name", "year", name="uq_member_examiner_fut1_option_year"),
    )

    id = db.Column(db.Integer, primary_key=True)
    member_id = db.Column(db.Integer, db.ForeignKey("academic_staff.id"), nullable=False, index=True)
    option_name = db.Column(db.String(120), nullable=False, index=True)
    status = db.Column(db.String(20), nullable=False, default="pending", index=True)
    year = db.Column(db.Integer, nullable=False, default=2026, index=True)
    created_on = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_on = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    member = db.relationship("AcademicStaff", backref=db.backref("examiner_fut1_selections", lazy=True))


class ExaminerCertificationFut2Selection(db.Model):
    __table_args__ = (
        db.UniqueConstraint("member_id", "option_name", "year", name="uq_member_examiner_fut2_option_year"),
    )

    id = db.Column(db.Integer, primary_key=True)
    member_id = db.Column(db.Integer, db.ForeignKey("academic_staff.id"), nullable=False, index=True)
    option_name = db.Column(db.String(120), nullable=False, index=True)
    status = db.Column(db.String(20), nullable=False, default="pending", index=True)
    year = db.Column(db.Integer, nullable=False, default=2026, index=True)
    created_on = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_on = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    member = db.relationship("AcademicStaff", backref=db.backref("examiner_fut2_selections", lazy=True))


class ExaminerCertificationRemoteTrainingSelection(db.Model):
    __table_args__ = (
        db.UniqueConstraint("member_id", "year", name="uq_member_examiner_remote_training_year"),
    )

    id = db.Column(db.Integer, primary_key=True)
    member_id = db.Column(db.Integer, db.ForeignKey("academic_staff.id"), nullable=False, index=True)
    status = db.Column(db.String(40), nullable=False, index=True)
    year = db.Column(db.Integer, nullable=False, default=2026, index=True)
    created_on = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_on = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    member = db.relationship("AcademicStaff", backref=db.backref("examiner_remote_training_selections", lazy=True))


class ExaminerCertificationAnnualMeetingSelection(db.Model):
    __table_args__ = (
        db.UniqueConstraint("member_id", "year", name="uq_member_examiner_annual_meeting_year"),
    )

    id = db.Column(db.Integer, primary_key=True)
    member_id = db.Column(db.Integer, db.ForeignKey("academic_staff.id"), nullable=False, index=True)
    status = db.Column(db.String(40), nullable=False, index=True)
    year = db.Column(db.Integer, nullable=False, default=2026, index=True)
    created_on = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_on = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    member = db.relationship("AcademicStaff", backref=db.backref("examiner_annual_meeting_selections", lazy=True))


class ExaminerCertificationRsgAnnualMeetingSelection(db.Model):
    __table_args__ = (
        db.UniqueConstraint("member_id", "year", name="uq_member_examiner_rsg_annual_meeting_year"),
    )

    id = db.Column(db.Integer, primary_key=True)
    member_id = db.Column(db.Integer, db.ForeignKey("academic_staff.id"), nullable=False, index=True)
    status = db.Column(db.String(40), nullable=False, index=True)
    year = db.Column(db.Integer, nullable=False, default=2026, index=True)
    created_on = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_on = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    member = db.relationship("AcademicStaff", backref=db.backref("examiner_rsg_annual_meeting_selections", lazy=True))


class SupervisorCertificationYear(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    year = db.Column(db.Integer, nullable=False, unique=True, index=True)
    is_archived = db.Column(db.Boolean, nullable=False, default=False, index=True)
    created_on = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_on = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )


class SupervisorCertificationFutSelection(db.Model):
    __table_args__ = (
        db.UniqueConstraint("member_id", "option_name", "year", name="uq_member_supervisor_fut_option_year"),
    )

    id = db.Column(db.Integer, primary_key=True)
    member_id = db.Column(db.Integer, db.ForeignKey("academic_staff.id"), nullable=False, index=True)
    option_name = db.Column(db.String(120), nullable=False, index=True)
    status = db.Column(db.String(20), nullable=False, default="pending", index=True)
    year = db.Column(db.Integer, nullable=False, default=2026, index=True)
    created_on = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_on = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    member = db.relationship("AcademicStaff", backref=db.backref("supervisor_fut_selections", lazy=True))


class SupervisorCertificationRemoteTrainingSelection(db.Model):
    __table_args__ = (
        db.UniqueConstraint("member_id", "year", name="uq_member_supervisor_remote_training_year"),
    )

    id = db.Column(db.Integer, primary_key=True)
    member_id = db.Column(db.Integer, db.ForeignKey("academic_staff.id"), nullable=False, index=True)
    status = db.Column(db.String(40), nullable=False, index=True)
    year = db.Column(db.Integer, nullable=False, default=2026, index=True)
    created_on = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_on = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    member = db.relationship("AcademicStaff", backref=db.backref("supervisor_remote_training_selections", lazy=True))


class SupervisorCertificationAnnualMeetingSelection(db.Model):
    __table_args__ = (
        db.UniqueConstraint("member_id", "year", name="uq_member_supervisor_annual_meeting_year"),
    )

    id = db.Column(db.Integer, primary_key=True)
    member_id = db.Column(db.Integer, db.ForeignKey("academic_staff.id"), nullable=False, index=True)
    status = db.Column(db.String(40), nullable=False, index=True)
    year = db.Column(db.Integer, nullable=False, default=2026, index=True)
    created_on = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_on = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    member = db.relationship("AcademicStaff", backref=db.backref("supervisor_annual_meeting_selections", lazy=True))


class InternStageYear(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    year = db.Column(db.Integer, nullable=False, unique=True, index=True)
    is_archived = db.Column(db.Boolean, nullable=False, default=False, index=True)
    created_on = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_on = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )


class InternStageFutSelection(db.Model):
    __table_args__ = (
        db.UniqueConstraint("member_id", "option_name", "year", name="uq_member_intern_stage_fut_option_year"),
    )

    id = db.Column(db.Integer, primary_key=True)
    member_id = db.Column(db.Integer, db.ForeignKey("academic_staff.id"), nullable=False, index=True)
    option_name = db.Column(db.String(120), nullable=False, index=True)
    status = db.Column(db.String(20), nullable=False, default="pending", index=True)
    year = db.Column(db.Integer, nullable=False, default=2026, index=True)
    created_on = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_on = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    member = db.relationship("AcademicStaff", backref=db.backref("intern_stage_fut_selections", lazy=True))


class InternStageRemoteTrainingSelection(db.Model):
    __table_args__ = (
        db.UniqueConstraint("member_id", "year", name="uq_member_intern_stage_remote_training_year"),
    )

    id = db.Column(db.Integer, primary_key=True)
    member_id = db.Column(db.Integer, db.ForeignKey("academic_staff.id"), nullable=False, index=True)
    status = db.Column(db.String(40), nullable=False, index=True)
    year = db.Column(db.Integer, nullable=False, default=2026, index=True)
    created_on = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_on = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    member = db.relationship("AcademicStaff", backref=db.backref("intern_stage_remote_training_selections", lazy=True))


class InternStage2Selection(db.Model):
    __table_args__ = (
        db.UniqueConstraint("member_id", "year", name="uq_member_intern_stage_2_year"),
    )

    id = db.Column(db.Integer, primary_key=True)
    member_id = db.Column(db.Integer, db.ForeignKey("academic_staff.id"), nullable=False, index=True)
    status = db.Column(db.String(40), nullable=False, index=True)
    year = db.Column(db.Integer, nullable=False, default=2026, index=True)
    created_on = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_on = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    member = db.relationship("AcademicStaff", backref=db.backref("intern_stage_2_selections", lazy=True))


class InternStage3Selection(db.Model):
    __table_args__ = (
        db.UniqueConstraint("member_id", "year", name="uq_member_intern_stage_3_year"),
    )

    id = db.Column(db.Integer, primary_key=True)
    member_id = db.Column(db.Integer, db.ForeignKey("academic_staff.id"), nullable=False, index=True)
    status = db.Column(db.String(40), nullable=False, index=True)
    year = db.Column(db.Integer, nullable=False, default=2026, index=True)
    created_on = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_on = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    member = db.relationship("AcademicStaff", backref=db.backref("intern_stage_3_selections", lazy=True))


class InternStageAnnualMeetingSelection(db.Model):
    __table_args__ = (
        db.UniqueConstraint("member_id", "year", name="uq_member_intern_stage_annual_meeting_year"),
    )

    id = db.Column(db.Integer, primary_key=True)
    member_id = db.Column(db.Integer, db.ForeignKey("academic_staff.id"), nullable=False, index=True)
    status = db.Column(db.String(40), nullable=False, index=True)
    year = db.Column(db.Integer, nullable=False, default=2026, index=True)
    created_on = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_on = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    member = db.relationship("AcademicStaff", backref=db.backref("intern_stage_annual_meeting_selections", lazy=True))


class ExamSession(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    exam_session_name = db.Column(db.String(160), nullable=False, default="", index=True)
    category = db.Column(db.String(80), nullable=False, default="", index=True)
    rsg_enabled = db.Column(db.Boolean, nullable=False, default=False)
    pen_enabled = db.Column(db.Boolean, nullable=False, default=False)
    pst_enabled = db.Column(db.Boolean, nullable=False, default=False)
    status = db.Column(db.String(20), nullable=False, index=True)
    session_date = db.Column(db.Date, nullable=False, index=True)
    date_confirmation_status = db.Column(db.String(40), nullable=False, default="Pending", index=True)
    minimum_candidates_required = db.Column(db.Integer, nullable=False, default=30)
    external_feedback_enabled = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    exam_session_organised_by = db.Column(db.String(40), nullable=False, default="the exam centre", index=True)
    contact_points = db.Column(db.Text, nullable=False, default="[]")
    considerations = db.Column(db.Text, nullable=False, default="")
    concat_session_ids = db.Column(db.Text, nullable=False, default="[]")
    shifts = db.Column(db.String(80), nullable=False, default="")
    modules = db.Column(db.String(120), nullable=False, default="")
    full_address_google_maps = db.Column(db.String(500), nullable=True)
    city = db.Column(db.String(120), nullable=True, index=True)
    province = db.Column(db.String(120), nullable=True, index=True)
    format = db.Column(db.String(20), nullable=False, index=True)
    location_url = db.Column(db.String(500), nullable=True)
    details_url = db.Column(db.String(500), nullable=True)
    public_journey_schedule_access = db.Column(db.Boolean, nullable=False, default=False)
    public_journey_entry_slips_access = db.Column(db.Boolean, nullable=False, default=False)
    schedule_folder_url = db.Column(db.String(500), nullable=True)
    exam_entry_slips_url = db.Column(db.String(500), nullable=True)
    session_pictures_folder_url = db.Column(db.String(500), nullable=True)
    absence_documentation_folder_url = db.Column(db.String(500), nullable=True)
    digitalised_exams_url = db.Column(db.String(500), nullable=True)
    non_available_member_ids = db.Column(db.Text, nullable=False, default="[]")
    emergency_contact_required = db.Column(db.Boolean, nullable=False, default=False)
    emergency_contact_not_required = db.Column(db.Boolean, nullable=False, default=False)
    emergency_contact_member_id = db.Column(db.Integer, db.ForeignKey("academic_staff.id"), nullable=True, index=True)
    emergency_contact_participation_status = db.Column(db.String(40), nullable=False, default="Pending", index=True)
    emergency_contact_start_time = db.Column(db.String(5), nullable=True)
    emergency_contact_end_time = db.Column(db.String(5), nullable=True)
    emergency_contact_additional_contacts = db.Column(db.Text, nullable=False, default="[]")
    emergency_contact_status_due_at = db.Column(db.Date, nullable=True)
    emergency_contact_status_due_stage = db.Column(db.String(40), nullable=True)
    emergency_contact_status_due_started_at = db.Column(db.DateTime(timezone=True), nullable=True)
    exam_centre_whatsapp_reminder_sent = db.Column(db.Boolean, nullable=False, default=False)
    exam_centre_email_reminder_sent = db.Column(db.Boolean, nullable=False, default=False)
    exam_centre_contact_reminders_sent = db.Column(db.Text, nullable=False, default="[]")
    emergency_contact_final_confirmation_sent = db.Column(db.Boolean, nullable=False, default=False)
    emergency_contact_role_check_verified = db.Column(db.Boolean, nullable=False, default=False)
    monthly_registrations_closed = db.Column(db.Boolean, nullable=False, default=False)
    monthly_registrations_closed_at = db.Column(db.DateTime(timezone=True), nullable=True)
    unified_candidate_total = db.Column(db.Integer, nullable=True)
    package_label_verification_status = db.Column(db.String(30), nullable=False, default="not_started", index=True)
    package_incident_previous_states = db.Column(db.Text, nullable=False, default="{}")
    package_label_verification_updated_at = db.Column(db.DateTime(timezone=True), nullable=True)
    package_label_verification_updated_by = db.Column(db.String(120), nullable=True)
    package_label_printing_status = db.Column(db.String(30), nullable=False, default="not_started", index=True)
    package_label_printing_updated_at = db.Column(db.DateTime(timezone=True), nullable=True)
    package_label_printing_updated_by = db.Column(db.String(120), nullable=True)
    room_package_sealing_status = db.Column(db.String(30), nullable=False, default="not_started", index=True)
    room_package_sealing_updated_at = db.Column(db.DateTime(timezone=True), nullable=True)
    room_package_sealing_updated_by = db.Column(db.String(120), nullable=True)
    return_packages_status = db.Column(db.String(30), nullable=False, default="not_started", index=True)
    return_packages_updated_at = db.Column(db.DateTime(timezone=True), nullable=True)
    return_packages_updated_by = db.Column(db.String(120), nullable=True)
    staff_member_ids_status = db.Column(db.String(30), nullable=False, default="not_started", index=True)
    staff_member_ids_updated_at = db.Column(db.DateTime(timezone=True), nullable=True)
    staff_member_ids_updated_by = db.Column(db.String(120), nullable=True)
    staff_member_ids_snapshot = db.Column(db.Text, nullable=False, default="[]")
    inclusion_final_items_status = db.Column(db.String(30), nullable=False, default="not_started", index=True)
    inclusion_final_items_updated_at = db.Column(db.DateTime(timezone=True), nullable=True)
    inclusion_final_items_updated_by = db.Column(db.String(120), nullable=True)
    session_box_sealing_status = db.Column(db.String(30), nullable=False, default="not_started", index=True)
    session_box_sealing_updated_at = db.Column(db.DateTime(timezone=True), nullable=True)
    session_box_sealing_updated_by = db.Column(db.String(120), nullable=True)
    created_on = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_on = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    def modules_list(self):
        return [module.strip() for module in self.modules.split(",") if module.strip()]

    def shifts_list(self):
        legacy_shift_map = {"Night": "Evening"}
        return [
            legacy_shift_map.get(shift.strip(), shift.strip())
            for shift in self.shifts.split(",")
            if shift.strip()
        ]

    def contact_points_list(self):
        try:
            values = json.loads(self.contact_points or "[]")
        except (TypeError, ValueError, json.JSONDecodeError):
            return []
        if not isinstance(values, list):
            return []
        contacts = []
        for value in values:
            if not isinstance(value, dict):
                continue
            full_name = (value.get("full_name") or "").strip()
            phone = (value.get("phone") or "").strip()
            email = (value.get("email") or "").strip()
            if not any([full_name, phone, email]):
                continue
            contacts.append({
                "full_name": full_name,
                "phone": phone,
                "email": email,
            })
        return contacts[:10]

    @staticmethod
    def contact_reminder_key(contact):
        return json.dumps([contact.get(field, "") for field in ("full_name", "phone", "email")], ensure_ascii=False)

    def contact_reminder_sent_keys(self):
        try:
            values = json.loads(self.exam_centre_contact_reminders_sent or "[]")
        except (TypeError, ValueError):
            return []
        return [value for value in values if isinstance(value, str)] if isinstance(values, list) else []

    def considerations_thread(self):
        raw_value = (self.considerations or "").strip()
        if not raw_value:
            return []
        try:
            payload = json.loads(raw_value)
        except (TypeError, ValueError, json.JSONDecodeError):
            return [{
                "id": "legacy",
                "text": raw_value,
                "author": "",
                "created_at": "",
                "replies": [],
            }]
        values = payload.get("comments", []) if isinstance(payload, dict) else payload
        if not isinstance(values, list):
            return []
        comments = []
        for value in values:
            if not isinstance(value, dict):
                continue
            text = (value.get("text") or "").strip()
            replies = []
            for reply in value.get("replies", []) if isinstance(value.get("replies", []), list) else []:
                if not isinstance(reply, dict):
                    continue
                reply_text = (reply.get("text") or "").strip()
                if not reply_text:
                    continue
                replies.append({
                    "id": (reply.get("id") or "").strip(),
                    "text": reply_text,
                    "author": (reply.get("author") or "").strip(),
                    "created_at": (reply.get("created_at") or "").strip(),
                })
            if not text and not replies:
                continue
            comments.append({
                "id": (value.get("id") or "").strip(),
                "text": text,
                "author": (value.get("author") or "").strip(),
                "to_user_id": value.get("to_user_id"),
                "to_full_name": (value.get("to_full_name") or "").strip(),
                "to_department": (value.get("to_department") or "").strip(),
                "created_at": (value.get("created_at") or "").strip(),
                "replies": replies,
            })
        return comments

    def concat_session_id_set(self):
        try:
            values = json.loads(self.concat_session_ids or "[]")
        except (TypeError, ValueError, json.JSONDecodeError):
            return set()
        if not isinstance(values, list):
            return set()
        return {int(value) for value in values if str(value).isdigit() and int(value) != self.id}

    def non_available_ids(self):
        try:
            return [
                int(value)
                for value in json.loads(self.non_available_member_ids or "[]")
                if str(value).isdigit()
            ]
        except (TypeError, ValueError, json.JSONDecodeError):
            return []

    def non_available_refs(self):
        try:
            values = json.loads(self.non_available_member_ids or "[]")
        except (TypeError, ValueError, json.JSONDecodeError):
            return []
        refs = []
        for value in values:
            text = str(value).strip()
            if text.isdigit():
                refs.append(text)
            elif text.startswith("staff:") or text.startswith("potential:"):
                refs.append(text)
        return refs

    def additional_emergency_contacts_list(self):
        try:
            values = json.loads(self.emergency_contact_additional_contacts or "[]")
        except (TypeError, ValueError, json.JSONDecodeError):
            return []
        contacts = []
        for value in values:
            if not isinstance(value, dict):
                continue
            member_id = value.get("member_id")
            if not str(member_id or "").isdigit():
                continue
            contacts.append({
                "member_id": int(member_id),
                "status": (value.get("status") or "Pending").strip() or "Pending",
                "start_time": (value.get("start_time") or "").strip(),
                "end_time": (value.get("end_time") or "").strip(),
            })
        return contacts

    def emergency_contact_rows(self):
        rows = [{
            "member_id": self.emergency_contact_member_id,
            "status": self.emergency_contact_participation_status or "Pending",
            "start_time": self.emergency_contact_start_time or "",
            "end_time": self.emergency_contact_end_time or "",
        }]
        rows.extend(self.additional_emergency_contacts_list())
        return rows

    emergency_contact_member = db.relationship("AcademicStaff", foreign_keys=[emergency_contact_member_id])


class ExamSessionAttendanceRequest(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    exam_session_id = db.Column(db.Integer, db.ForeignKey("exam_session.id"), nullable=False, index=True)
    candidate_number = db.Column(db.String(80), nullable=False)
    candidate_full_name = db.Column(db.String(200), nullable=False)
    included_sessions_json = db.Column(db.Text, nullable=False, default="[]")
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    exam_session = db.relationship("ExamSession", backref=db.backref("attendance_requests", lazy=True, cascade="all, delete-orphan"))


class ExamSessionJourneyShare(db.Model):
    __table_args__ = (
        db.UniqueConstraint("token", name="uq_exam_session_journey_share_token"),
        db.UniqueConstraint("exam_session_id", "audience", name="uq_exam_session_journey_share_audience"),
        db.CheckConstraint("audience IN ('institution', 'public', 'external', 'external_public')", name="ck_exam_session_journey_share_audience"),
    )

    id = db.Column(db.Integer, primary_key=True)
    exam_session_id = db.Column(db.Integer, db.ForeignKey("exam_session.id"), nullable=False, index=True)
    audience = db.Column(db.String(20), nullable=False, default="institution", index=True)
    token = db.Column(db.String(96), nullable=False, unique=True, index=True)
    is_enabled = db.Column(db.Boolean, nullable=False, default=True, index=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )
    created_by = db.Column(db.String(120), nullable=True)
    last_copied_at = db.Column(db.DateTime(timezone=True), nullable=True)
    revoked_at = db.Column(db.DateTime(timezone=True), nullable=True)
    revoked_by = db.Column(db.String(120), nullable=True)
    regenerated_at = db.Column(db.DateTime(timezone=True), nullable=True)
    regenerated_by = db.Column(db.String(120), nullable=True)

    exam_session = db.relationship("ExamSession", backref=db.backref("journey_shares", lazy=True, cascade="all, delete-orphan"))


class ExamCentreFeedback(db.Model):
    __table_args__ = tuple(db.CheckConstraint(f"{field}_score BETWEEN 1 AND 10", name=f"ck_centre_feedback_{field}")
                          for field in ("organisation", "candidate_experience", "communication", "overall"))
    id = db.Column(db.Integer, primary_key=True)
    exam_session_id = db.Column(db.Integer, db.ForeignKey("exam_session.id"), nullable=False, unique=True, index=True)
    share_id = db.Column(db.Integer, db.ForeignKey("exam_session_journey_share.id"), nullable=False)
    session_year = db.Column(db.Integer, nullable=False, index=True)
    session_name = db.Column(db.String(500), nullable=False)
    language = db.Column(db.String(2), nullable=False)
    organisation_score = db.Column(db.Integer, nullable=False)
    organisation_comment = db.Column(db.Text, nullable=False, default="")
    candidate_experience_score = db.Column(db.Integer, nullable=False)
    candidate_experience_comment = db.Column(db.Text, nullable=False, default="")
    communication_score = db.Column(db.Integer, nullable=False)
    communication_comment = db.Column(db.Text, nullable=False, default="")
    overall_score = db.Column(db.Integer, nullable=False)
    overall_comment = db.Column(db.Text, nullable=False, default="")
    worked_well = db.Column(db.Text, nullable=False, default="")
    improvements_noticed = db.Column(db.Text, nullable=False, default="")
    improvements_needed = db.Column(db.Text, nullable=False, default="")
    submitted_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), index=True)
    exam_session = db.relationship("ExamSession", backref=db.backref("centre_feedback", uselist=False, cascade="all, delete-orphan"))


class ExamFeedbackInstitution(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    exam_session_id = db.Column(db.Integer, db.ForeignKey('exam_session.id'), nullable=False, index=True)
    name = db.Column(db.String(200), nullable=False)
    exam_session = db.relationship('ExamSession', backref=db.backref('feedback_institutions', cascade='all, delete-orphan'))
    active = db.Column(db.Boolean, nullable=False, default=True)


class ExternalInstitutionFeedback(db.Model):
    __table_args__ = tuple(db.CheckConstraint(f"{field}_score BETWEEN 1 AND 10", name=f"ck_external_feedback_{field}")
                          for field in ("organisation", "candidate_experience", "communication", "overall"))
    id = db.Column(db.Integer, primary_key=True)
    exam_session_id = db.Column(db.Integer, db.ForeignKey("exam_session.id"), nullable=False, index=True)
    institution_id = db.Column(db.Integer, db.ForeignKey('exam_feedback_institution.id'), nullable=False, unique=True)
    institution = db.relationship('ExamFeedbackInstitution', backref=db.backref('feedback', uselist=False, cascade='all, delete-orphan'))
    institution_name = db.Column(db.String(200), nullable=False)
    share_id = db.Column(db.Integer, db.ForeignKey("exam_session_journey_share.id"), nullable=False)
    session_year = db.Column(db.Integer, nullable=False, index=True)
    session_name = db.Column(db.String(500), nullable=False)
    language = db.Column(db.String(2), nullable=False)
    organisation_score = db.Column(db.Integer, nullable=False)
    organisation_comment = db.Column(db.Text, nullable=False, default="")
    candidate_experience_score = db.Column(db.Integer, nullable=False)
    candidate_experience_comment = db.Column(db.Text, nullable=False, default="")
    communication_score = db.Column(db.Integer, nullable=False)
    communication_comment = db.Column(db.Text, nullable=False, default="")
    overall_score = db.Column(db.Integer, nullable=False)
    overall_comment = db.Column(db.Text, nullable=False, default="")
    worked_well = db.Column(db.Text, nullable=False, default="")
    improvements_noticed = db.Column(db.Text, nullable=False, default="")
    improvements_needed = db.Column(db.Text, nullable=False, default="")
    submitted_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), index=True)
    exam_session = db.relationship("ExamSession", backref=db.backref("external_feedback_responses", cascade="all, delete-orphan"))


class StaffMonitoringReview(db.Model):
    __table_args__ = (db.UniqueConstraint('member_id', 'period', name='uq_staff_monitoring_period'),)
    id = db.Column(db.Integer, primary_key=True)
    member_id = db.Column(db.Integer, db.ForeignKey('academic_staff.id'), nullable=False, index=True)
    period = db.Column(db.Integer, nullable=False)  # 0 = complete history
    source_signature = db.Column(db.String(64), nullable=False)
    content_json = db.Column(db.Text, nullable=False)
    internal_notes = db.Column(db.Text, nullable=False, default='')
    updated_by = db.Column(db.String(160), nullable=False)
    updated_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    revision = db.Column(db.Integer, nullable=False, default=1)
    __mapper_args__ = {'version_id_col': revision}


class StaffMonitoringHistory(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    review_id = db.Column(db.Integer, db.ForeignKey('staff_monitoring_review.id'), nullable=False, index=True)
    revision = db.Column(db.Integer, nullable=False)
    content_json = db.Column(db.Text, nullable=False)
    internal_notes = db.Column(db.Text, nullable=False, default='')
    source_signature = db.Column(db.String(64), nullable=False)
    actor = db.Column(db.String(160), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))


class StaffExamSessionsShare(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    person_ref = db.Column(db.String(80), nullable=False, unique=True, index=True)
    token = db.Column(db.String(96), nullable=False, unique=True, index=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    submissions = db.relationship("StaffExamSessionSubmission", backref="share", cascade="all, delete-orphan")


class StaffExamSessionSubmission(db.Model):
    __table_args__ = (db.UniqueConstraint("share_id", "exam_session_id", "assignment_type", "assignment_id",
                                         name="uq_staff_exam_session_submission"),)
    id = db.Column(db.Integer, primary_key=True)
    share_id = db.Column(db.Integer, db.ForeignKey("staff_exam_sessions_share.id"), nullable=False, index=True)
    exam_session_id = db.Column(db.Integer, db.ForeignKey("exam_session.id"), nullable=False, index=True)
    assignment_type = db.Column(db.String(40), nullable=False)
    assignment_id = db.Column(db.Integer, nullable=False)
    submitted_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    exam_session = db.relationship("ExamSession", backref=db.backref("staff_submissions", cascade="all, delete-orphan"))


class StaffExamSessionReport(db.Model):
    edit_history = db.Column(db.Text, nullable=False, default="[]", server_default="[]")
    id = db.Column(db.Integer, primary_key=True)
    exam_session_id = db.Column(db.Integer, db.ForeignKey("exam_session.id"), nullable=False, unique=True)
    author_name = db.Column(db.String(300), nullable=False, default="", server_default="")
    author_person_ref = db.Column(db.String(80), nullable=False, default="", server_default="")
    submission_id = db.Column(db.Integer, db.ForeignKey("staff_exam_session_submission.id"), nullable=False, unique=True)
    schedule_outcome = db.Column(db.String(40), nullable=False)
    facilities_outcome = db.Column(db.String(40), nullable=False, default="")
    facilities_comments = db.Column(db.Text, nullable=False, default="")
    emergency_pack_outcome = db.Column(db.String(40), nullable=False, default="")
    emergency_pack_reasons = db.Column(db.Text, nullable=False, default="")
    return_verification = db.Column(db.Text, nullable=False, default="[]", server_default="[]")
    return_instructions_confirmed = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    return_instructions_context = db.Column(db.Text, nullable=False, default="{}", server_default="{}")
    staff_assessments = db.Column(db.Text, nullable=False, default="[]", server_default="[]")
    marketing_confirmed = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    marketing_media = db.Column(db.Text, nullable=False, default="[]", server_default="[]")
    speakers_dice_collected = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    centre_feedback_confirmed = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    recordings_reminder_confirmed = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    optional_comments = db.Column(db.Text, nullable=False, default="", server_default="")
    module_comments = db.Column(db.Text, nullable=True)
    important_considerations = db.Column(db.Text, nullable=False, default="{}", server_default="{}")
    absent_candidates_checked = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    submitted_candidates_checked = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    rw_files_uploaded_checked = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    rw_files_matched_checked = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    listening_files_uploaded_checked = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    listening_files_matched_checked = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    examiner_marks_checked = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    speaking_records_checked = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    it_issues = db.Column(db.Boolean, nullable=True)
    it_absences = db.Column(db.Text, nullable=False, default="[]", server_default="[]")
    component_completion = db.Column(db.String(30), nullable=False, default="", server_default="")
    component_absences = db.Column(db.Text, nullable=False, default="[]", server_default="[]")
    listening_speaking_components_checked = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    session_completed_checked = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    reasons = db.Column(db.Text, nullable=False, default="")
    submitted_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    submission = db.relationship("StaffExamSessionSubmission", backref=db.backref("session_report", uselist=False, cascade="all, delete-orphan"))


class StaffSessionReportMedia(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    submission_id = db.Column(db.Integer, db.ForeignKey("staff_exam_session_submission.id"), nullable=False, index=True)
    file_id = db.Column(db.String(160), nullable=False, unique=True)
    folder_id = db.Column(db.String(160), nullable=False)
    filename = db.Column(db.String(500), nullable=False)
    mime_type = db.Column(db.String(160), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    submission = db.relationship("StaffExamSessionSubmission", backref=db.backref("report_media", cascade="all, delete-orphan"))


class StaffExamSessionEndChecks(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    submission_id = db.Column(db.Integer, db.ForeignKey("staff_exam_session_submission.id"), nullable=False, unique=True, index=True)
    attendance = db.Column(db.Boolean, nullable=False, default=False)
    return_papers = db.Column(db.Boolean, nullable=False, default=False)
    recordings = db.Column(db.Boolean, nullable=False, default=False)
    audiovisual = db.Column(db.Boolean, nullable=False, default=False)
    end_report = db.Column(db.Boolean, nullable=False, default=False)
    centre_feedback = db.Column(db.Boolean, nullable=False, default=False)
    printed_attendance = db.Column(db.Boolean, nullable=False, default=False)
    updated_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))
    submission = db.relationship("StaffExamSessionSubmission", backref=db.backref("end_checks", uselist=False, cascade="all, delete-orphan"))


class ExamSessionYear(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    year = db.Column(db.Integer, nullable=False, unique=True, index=True)
    is_archived = db.Column(db.Boolean, nullable=False, default=False, index=True)
    created_on = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_on = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )


class ExamSessionScheduleWorkflow(db.Model):
    __table_args__ = (
        db.UniqueConstraint("exam_session_id", name="uq_exam_session_schedule_workflow"),
    )

    id = db.Column(db.Integer, primary_key=True)
    exam_session_id = db.Column(db.Integer, db.ForeignKey("exam_session.id"), nullable=False, index=True)
    status = db.Column(db.String(40), nullable=False, default="Not started", index=True)
    next_action_due_at = db.Column(db.Date, nullable=True, index=True)
    review_round = db.Column(db.Integer, nullable=False, default=0)
    last_sent_at = db.Column(db.DateTime(timezone=True), nullable=True)
    changes_requested_at = db.Column(db.DateTime(timezone=True), nullable=True)
    approved_at = db.Column(db.DateTime(timezone=True), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    exam_session = db.relationship("ExamSession", backref=db.backref("schedule_workflow", uselist=False))


class ExamSessionScheduleNote(db.Model):
    __tablename__ = "exam_session_schedule_note"

    id = db.Column(db.Integer, primary_key=True)
    workflow_id = db.Column(db.Integer, db.ForeignKey("exam_session_schedule_workflow.id"), nullable=False, index=True)
    note_id = db.Column(db.String(64), nullable=False, unique=True, index=True)
    note_text = db.Column(db.Text, nullable=False)
    from_user_id = db.Column(db.Integer, db.ForeignKey("app_user.id"), nullable=True, index=True)
    from_full_name = db.Column(db.String(160), nullable=True)
    from_department = db.Column(db.String(40), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), index=True)

    workflow = db.relationship("ExamSessionScheduleWorkflow", backref=db.backref("notes", lazy=True, cascade="all, delete-orphan"))


class ExamSessionScheduleNoteMention(db.Model):
    __tablename__ = "exam_session_schedule_note_mention"
    __table_args__ = (
        db.UniqueConstraint("note_id", "to_user_id", name="uq_schedule_note_recipient"),
    )

    id = db.Column(db.Integer, primary_key=True)
    note_id = db.Column(db.String(64), nullable=False, index=True)
    workflow_id = db.Column(db.Integer, db.ForeignKey("exam_session_schedule_workflow.id"), nullable=False, index=True)
    from_user_id = db.Column(db.Integer, db.ForeignKey("app_user.id"), nullable=True, index=True)
    from_full_name = db.Column(db.String(160), nullable=True)
    from_department = db.Column(db.String(40), nullable=True)
    to_user_id = db.Column(db.Integer, db.ForeignKey("app_user.id"), nullable=True, index=True)
    to_full_name = db.Column(db.String(160), nullable=True)
    to_department = db.Column(db.String(40), nullable=True)
    comment_text = db.Column(db.Text, nullable=False)
    is_read = db.Column(db.Boolean, nullable=False, default=False, index=True)
    read_by_user_id = db.Column(db.Integer, db.ForeignKey("app_user.id"), nullable=True, index=True)
    read_on = db.Column(db.DateTime(timezone=True), nullable=True)
    created_on = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_on = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    workflow = db.relationship("ExamSessionScheduleWorkflow", backref=db.backref("note_mentions", lazy=True, cascade="all, delete-orphan"))


class ExamSessionStaffingNote(db.Model):
    __tablename__ = "exam_session_staffing_note"

    id = db.Column(db.Integer, primary_key=True)
    exam_session_id = db.Column(db.Integer, db.ForeignKey("exam_session.id"), nullable=False, index=True)
    note_id = db.Column(db.String(64), nullable=False, unique=True, index=True)
    note_context = db.Column(db.String(40), nullable=False, default="staffing", server_default="staffing")
    note_text = db.Column(db.Text, nullable=False)
    from_user_id = db.Column(db.Integer, db.ForeignKey("app_user.id"), nullable=True, index=True)
    from_full_name = db.Column(db.String(160), nullable=True)
    from_department = db.Column(db.String(40), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), index=True)

    exam_session = db.relationship("ExamSession", backref=db.backref("staffing_notes", lazy=True, cascade="all, delete-orphan"))


class ExamSessionStaffingNoteMention(db.Model):
    __tablename__ = "exam_session_staffing_note_mention"
    __table_args__ = (
        db.UniqueConstraint("note_id", "to_user_id", name="uq_staffing_note_recipient"),
    )

    id = db.Column(db.Integer, primary_key=True)
    note_id = db.Column(db.String(64), nullable=False, index=True)
    exam_session_id = db.Column(db.Integer, db.ForeignKey("exam_session.id"), nullable=False, index=True)
    note_context = db.Column(db.String(40), nullable=False, default="staffing", server_default="staffing")
    from_user_id = db.Column(db.Integer, db.ForeignKey("app_user.id"), nullable=True, index=True)
    from_full_name = db.Column(db.String(160), nullable=True)
    from_department = db.Column(db.String(40), nullable=True)
    to_user_id = db.Column(db.Integer, db.ForeignKey("app_user.id"), nullable=True, index=True)
    to_full_name = db.Column(db.String(160), nullable=True)
    to_department = db.Column(db.String(40), nullable=True)
    comment_text = db.Column(db.Text, nullable=False)
    is_read = db.Column(db.Boolean, nullable=False, default=False, index=True)
    read_by_user_id = db.Column(db.Integer, db.ForeignKey("app_user.id"), nullable=True, index=True)
    read_on = db.Column(db.DateTime(timezone=True), nullable=True)
    created_on = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_on = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    exam_session = db.relationship("ExamSession", backref=db.backref("staffing_note_mentions", lazy=True, cascade="all, delete-orphan"))


class ExamSessionShipmentNote(db.Model):
    __tablename__ = "exam_session_shipment_note"

    id = db.Column(db.Integer, primary_key=True)
    bundle_id = db.Column(db.Integer, db.ForeignKey("exam_session_shipment_bundle.id"), nullable=False, index=True)
    note_id = db.Column(db.String(64), nullable=False, unique=True, index=True)
    note_context = db.Column(db.String(40), nullable=False, default="shipments", server_default="shipments")
    note_text = db.Column(db.Text, nullable=False)
    from_user_id = db.Column(db.Integer, db.ForeignKey("app_user.id"), nullable=True, index=True)
    from_full_name = db.Column(db.String(160), nullable=True)
    from_department = db.Column(db.String(40), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), index=True)

    bundle = db.relationship("ExamSessionShipmentBundle", backref=db.backref("notes", lazy=True, cascade="all, delete-orphan"))


class ExamSessionShipmentNoteMention(db.Model):
    __tablename__ = "exam_session_shipment_note_mention"
    __table_args__ = (
        db.UniqueConstraint("note_id", "to_user_id", name="uq_shipment_note_recipient"),
    )

    id = db.Column(db.Integer, primary_key=True)
    note_id = db.Column(db.String(64), nullable=False, index=True)
    bundle_id = db.Column(db.Integer, db.ForeignKey("exam_session_shipment_bundle.id"), nullable=False, index=True)
    note_context = db.Column(db.String(40), nullable=False, default="shipments", server_default="shipments")
    from_user_id = db.Column(db.Integer, db.ForeignKey("app_user.id"), nullable=True, index=True)
    from_full_name = db.Column(db.String(160), nullable=True)
    from_department = db.Column(db.String(40), nullable=True)
    to_user_id = db.Column(db.Integer, db.ForeignKey("app_user.id"), nullable=True, index=True)
    to_full_name = db.Column(db.String(160), nullable=True)
    to_department = db.Column(db.String(40), nullable=True)
    comment_text = db.Column(db.Text, nullable=False)
    is_read = db.Column(db.Boolean, nullable=False, default=False, index=True)
    read_by_user_id = db.Column(db.Integer, db.ForeignKey("app_user.id"), nullable=True, index=True)
    read_on = db.Column(db.DateTime(timezone=True), nullable=True)
    created_on = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_on = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    bundle = db.relationship("ExamSessionShipmentBundle", backref=db.backref("note_mentions", lazy=True, cascade="all, delete-orphan"))


class ExamSessionStaffingControl(db.Model):
    __table_args__ = (
        db.UniqueConstraint("exam_session_id", name="uq_exam_session_staffing_control"),
    )

    id = db.Column(db.Integer, primary_key=True)
    exam_session_id = db.Column(db.Integer, db.ForeignKey("exam_session.id"), nullable=False, index=True)
    staffing_due_at = db.Column(db.Date, nullable=True, index=True)
    schedule_notification_confirmed = db.Column(db.Boolean, nullable=False, default=False)
    note = db.Column(db.Text, nullable=True)
    updated_by = db.Column(db.String(120), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    exam_session = db.relationship("ExamSession", backref=db.backref("staffing_control", uselist=False))


class StaffLogisticsCard(db.Model):
    reimbursements_enabled = db.Column(db.Boolean,nullable=False,default=False,server_default=db.false())
    instructions_html = db.Column(db.Text, nullable=False, default='', server_default='')
    __table_args__ = (db.Index('uq_active_staff_logistics_card', 'person_ref', 'group_session_ids', unique=True,
                             sqlite_where=db.text('active = 1'), postgresql_where=db.text('active = true')),)
    id = db.Column(db.Integer, primary_key=True)
    person_ref = db.Column(db.String(80), nullable=False, index=True)
    staff_name = db.Column(db.String(300), nullable=False)
    group_session_ids = db.Column(db.Text, nullable=False, default='[]')
    session_ids = db.Column(db.Text, nullable=False, default='[]')
    assignment_signature = db.Column(db.Text, nullable=False, default='{}')
    description = db.Column(db.Text, nullable=False, default='')
    links = db.Column(db.Text, nullable=False, default='[]')
    status = db.Column(db.String(20), nullable=False, default='Pending')
    active = db.Column(db.Boolean, nullable=False, default=True, index=True)
    updated_by = db.Column(db.String(160), nullable=True)
    updated_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))


class StaffLogisticsMigration(db.Model):
    id = db.Column(db.Integer, primary_key=True)


class InternLogisticsDefaultsMigration(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    completed_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))


class ExamSessionLogisticsControl(db.Model):
    __table_args__ = (
        db.UniqueConstraint("exam_session_id", name="uq_exam_session_logistics_control"),
    )

    id = db.Column(db.Integer, primary_key=True)
    exam_session_id = db.Column(db.Integer, db.ForeignKey("exam_session.id"), nullable=False, index=True)
    logistics_due_at = db.Column(db.Date, nullable=True, index=True)
    note = db.Column(db.Text, nullable=True)
    updated_by = db.Column(db.String(120), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    exam_session = db.relationship("ExamSession", backref=db.backref("logistics_control", uselist=False))


class ExamSessionFinanceControl(db.Model):
    __table_args__ = (
        db.UniqueConstraint("exam_session_id", name="uq_exam_session_finance_control"),
    )

    id = db.Column(db.Integer, primary_key=True)
    exam_session_id = db.Column(db.Integer, db.ForeignKey("exam_session.id"), nullable=False, index=True)
    status = db.Column(db.String(40), nullable=False, default="Not applicable", index=True)
    additional_institutions = db.Column(db.Text, nullable=False, default="[]")
    comments = db.Column(db.Text, nullable=False, default="", server_default="")
    institutions_confirmed_with_admin = db.Column(db.Boolean, nullable=False, default=False)
    finance_due_at = db.Column(db.Date, nullable=True, index=True)
    evidence_url = db.Column(db.String(500), nullable=True)
    note = db.Column(db.Text, nullable=True)
    responsible_department = db.Column(db.String(40), nullable=False, default="FINANCE", index=True)
    reviewed_at = db.Column(db.DateTime(timezone=True), nullable=True)
    cleared_at = db.Column(db.DateTime(timezone=True), nullable=True)
    hold_at = db.Column(db.DateTime(timezone=True), nullable=True)
    exception_approved_at = db.Column(db.DateTime(timezone=True), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )
    updated_by = db.Column(db.String(120), nullable=True)

    exam_session = db.relationship("ExamSession", backref=db.backref("finance_control", uselist=False))


class ExamSessionFinanceEvent(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    finance_control_id = db.Column(db.Integer, db.ForeignKey("exam_session_finance_control.id"), nullable=False, index=True)
    event_type = db.Column(db.String(60), nullable=False, default="updated", index=True)
    previous_status = db.Column(db.String(40), nullable=True)
    new_status = db.Column(db.String(40), nullable=False)
    previous_finance_due_at = db.Column(db.Date, nullable=True)
    new_finance_due_at = db.Column(db.Date, nullable=True)
    note = db.Column(db.Text, nullable=True)
    evidence_url = db.Column(db.String(500), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    created_by = db.Column(db.String(120), nullable=True)

    finance_control = db.relationship("ExamSessionFinanceControl", backref=db.backref("events", lazy=True, cascade="all, delete-orphan"))


class ExamSessionSinapsisControl(db.Model):
    __table_args__ = (
        db.UniqueConstraint("exam_session_id", name="uq_exam_session_sinapsis_control"),
    )

    id = db.Column(db.Integer, primary_key=True)
    exam_session_id = db.Column(db.Integer, db.ForeignKey("exam_session.id"), nullable=False, index=True)
    status = db.Column(db.String(40), nullable=False, default="Not reviewed", index=True)
    return_materials_method = db.Column(db.String(60), nullable=True)
    return_handover_staff_id = db.Column(db.Integer, db.ForeignKey("academic_staff.id"), nullable=True)
    combined_return_drop_off_address_url = db.Column(db.String(2000), nullable=True)
    return_drop_off_address_url = db.Column(db.String(2000), nullable=True)
    return_materials_label_url = db.Column(db.String(2000), nullable=True)
    combined_return_materials_label_url = db.Column(db.String(2000), nullable=True)
    combined_return_session_ids_json = db.Column(db.Text, nullable=False, default="[]")
    return_materials_local_override = db.Column(db.Boolean, nullable=False, default=False)
    return_started_on = db.Column(db.Date, nullable=True)
    return_recipient_confirmed_on = db.Column(db.Date, nullable=True)
    return_recipient_ref = db.Column(db.String(80), nullable=True)
    return_review_required = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    return_reviewed_at = db.Column(db.DateTime(timezone=True), nullable=True)
    return_completed_at = db.Column(db.DateTime(timezone=True), nullable=True)
    return_estimated_arrival_date = db.Column(db.Date, nullable=True)
    return_arrival_year_override = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    return_received_date = db.Column(db.Date, nullable=True)
    return_received_at = db.Column(db.DateTime(timezone=True), nullable=True)
    return_received_by = db.Column(db.String(120), nullable=True)
    return_received_location = db.Column(db.String(32), nullable=True)
    return_instructions_title = db.Column(db.String(200), nullable=False, default='', server_default='')
    return_instructions_html = db.Column(db.Text, nullable=False, default='', server_default='')
    return_shipping_label_id = db.Column(db.String(160), db.ForeignKey('return_shipping_label.file_id'), nullable=True)
    combined_return_shipping_label_id = db.Column(db.String(160), db.ForeignKey('return_shipping_label.file_id'), nullable=True)
    return_shipping_label = db.relationship('ReturnShippingLabel', foreign_keys=[return_shipping_label_id])
    combined_return_shipping_label = db.relationship('ReturnShippingLabel', foreign_keys=[combined_return_shipping_label_id])
    sinapsis_due_at = db.Column(db.Date, nullable=True, index=True)
    evidence_url = db.Column(db.String(500), nullable=True)
    note = db.Column(db.Text, nullable=True)
    responsible_department = db.Column(db.String(40), nullable=False, default="ADMIN", index=True)
    reviewed_at = db.Column(db.DateTime(timezone=True), nullable=True)
    ready_at = db.Column(db.DateTime(timezone=True), nullable=True)
    needs_correction_at = db.Column(db.DateTime(timezone=True), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )
    updated_by = db.Column(db.String(120), nullable=True)

    @property
    def combined_return_session_ids(self):
        try:
            value = json.loads(self.combined_return_session_ids_json or "[]")
            return value if isinstance(value, list) else []
        except (ValueError, TypeError):
            return []

    exam_session = db.relationship("ExamSession", backref=db.backref("sinapsis_control", uselist=False))


class SupervisorMaterialReturn(db.Model):
    """Shared return checks, snapshotted against the shipment they verified."""
    exam_session_id = db.Column(db.Integer, db.ForeignKey('exam_session.id'), primary_key=True)
    context_hash = db.Column(db.String(64), nullable=False)
    context_json = db.Column(db.Text, nullable=False)
    states_json = db.Column(db.Text, nullable=False, default='{}')
    revision = db.Column(db.String(32), nullable=False)
    updated_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_by = db.Column(db.String(120), nullable=True)
    exam_session = db.relationship('ExamSession', backref=db.backref('supervisor_material_return', uselist=False, cascade='all, delete-orphan'))


class ExamSessionSinapsisChecklistItem(db.Model):
    __table_args__ = (
        db.UniqueConstraint("sinapsis_control_id", "item_key", name="uq_sinapsis_control_item"),
    )

    id = db.Column(db.Integer, primary_key=True)
    sinapsis_control_id = db.Column(db.Integer, db.ForeignKey("exam_session_sinapsis_control.id"), nullable=False, index=True)
    item_key = db.Column(db.String(80), nullable=False, index=True)
    label = db.Column(db.String(240), nullable=False)
    description = db.Column(db.Text, nullable=True)
    is_required = db.Column(db.Boolean, nullable=False, default=True)
    is_checked = db.Column(db.Boolean, nullable=False, default=False)
    needs_review = db.Column(db.Boolean, nullable=False, default=False)
    checked_at = db.Column(db.DateTime(timezone=True), nullable=True)
    checked_by = db.Column(db.String(120), nullable=True)
    note = db.Column(db.Text, nullable=True)
    display_order = db.Column(db.Integer, nullable=False, default=0)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    sinapsis_control = db.relationship("ExamSessionSinapsisControl", backref=db.backref("checklist_items", lazy=True, cascade="all, delete-orphan"))


class ExamSessionSinapsisEvent(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    sinapsis_control_id = db.Column(db.Integer, db.ForeignKey("exam_session_sinapsis_control.id"), nullable=False, index=True)
    event_type = db.Column(db.String(60), nullable=False, default="updated", index=True)
    previous_status = db.Column(db.String(40), nullable=True)
    new_status = db.Column(db.String(40), nullable=False)
    note = db.Column(db.Text, nullable=True)
    evidence_url = db.Column(db.String(500), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    created_by = db.Column(db.String(120), nullable=True)

    sinapsis_control = db.relationship("ExamSessionSinapsisControl", backref=db.backref("events", lazy=True, cascade="all, delete-orphan"))


class ExamSessionCommunicationsControl(db.Model):
    __table_args__ = (
        db.UniqueConstraint("exam_session_id", name="uq_exam_session_communications_control"),
    )

    id = db.Column(db.Integer, primary_key=True)
    exam_session_id = db.Column(db.Integer, db.ForeignKey("exam_session.id"), nullable=False, index=True)
    status = db.Column(db.String(40), nullable=False, default="Not started", index=True)
    communications_due_at = db.Column(db.Date, nullable=True, index=True)
    evidence_url = db.Column(db.String(500), nullable=True)
    note = db.Column(db.Text, nullable=True)
    responsible_department = db.Column(db.String(40), nullable=False, default="ADMIN", index=True)
    started_at = db.Column(db.DateTime(timezone=True), nullable=True)
    needs_follow_up_at = db.Column(db.DateTime(timezone=True), nullable=True)
    completed_at = db.Column(db.DateTime(timezone=True), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )
    updated_by = db.Column(db.String(120), nullable=True)

    exam_session = db.relationship("ExamSession", backref=db.backref("communications_control", uselist=False))


class ExamSessionCommunicationsChecklistItem(db.Model):
    __table_args__ = (
        db.UniqueConstraint("communications_control_id", "group_key", "item_key", name="uq_communications_control_group_item"),
    )

    id = db.Column(db.Integer, primary_key=True)
    communications_control_id = db.Column(db.Integer, db.ForeignKey("exam_session_communications_control.id"), nullable=False, index=True)
    group_key = db.Column(db.String(40), nullable=False, index=True)
    item_key = db.Column(db.String(80), nullable=False, index=True)
    label = db.Column(db.String(240), nullable=False)
    description = db.Column(db.Text, nullable=True)
    is_required = db.Column(db.Boolean, nullable=False, default=True)
    is_checked = db.Column(db.Boolean, nullable=False, default=False)
    checked_at = db.Column(db.DateTime(timezone=True), nullable=True)
    checked_by = db.Column(db.String(120), nullable=True)
    note = db.Column(db.Text, nullable=True)
    display_order = db.Column(db.Integer, nullable=False, default=0)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    communications_control = db.relationship("ExamSessionCommunicationsControl", backref=db.backref("checklist_items", lazy=True, cascade="all, delete-orphan"))


class ExamSessionCommunicationsEvent(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    communications_control_id = db.Column(db.Integer, db.ForeignKey("exam_session_communications_control.id"), nullable=False, index=True)
    event_type = db.Column(db.String(60), nullable=False, default="updated", index=True)
    previous_status = db.Column(db.String(40), nullable=True)
    new_status = db.Column(db.String(40), nullable=False)
    note = db.Column(db.Text, nullable=True)
    evidence_url = db.Column(db.String(500), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    created_by = db.Column(db.String(120), nullable=True)

    communications_control = db.relationship("ExamSessionCommunicationsControl", backref=db.backref("events", lazy=True, cascade="all, delete-orphan"))


class ExamSessionIncident(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    exam_session_id = db.Column(db.Integer, db.ForeignKey("exam_session.id"), nullable=False, index=True)
    affected_block = db.Column(db.String(30), nullable=False, default='general', server_default='general', index=True)
    incident_type = db.Column(db.String(80), nullable=False, index=True)
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, nullable=True)
    severity = db.Column(db.String(20), nullable=False, default="Medium", index=True)
    status = db.Column(db.String(30), nullable=False, default="Open", index=True)
    responsible_department = db.Column(db.String(40), nullable=False, default="ADMIN", index=True)
    due_at = db.Column(db.Date, nullable=True, index=True)
    evidence_url = db.Column(db.String(500), nullable=True)
    resolution_note = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )
    created_by = db.Column(db.String(120), nullable=True)
    updated_by = db.Column(db.String(120), nullable=True)
    resolved_at = db.Column(db.DateTime(timezone=True), nullable=True)
    cancelled_at = db.Column(db.DateTime(timezone=True), nullable=True)

    exam_session = db.relationship("ExamSession", backref=db.backref("incidents", lazy=True, cascade="all, delete-orphan"))


class ExamSessionIncidentChecklistItem(db.Model):
    __table_args__ = (
        db.UniqueConstraint("incident_id", "item_key", name="uq_incident_item"),
    )

    id = db.Column(db.Integer, primary_key=True)
    incident_id = db.Column(db.Integer, db.ForeignKey("exam_session_incident.id"), nullable=False, index=True)
    item_key = db.Column(db.String(80), nullable=False, index=True)
    label = db.Column(db.String(260), nullable=False)
    description = db.Column(db.Text, nullable=True)
    is_required = db.Column(db.Boolean, nullable=False, default=True)
    is_checked = db.Column(db.Boolean, nullable=False, default=False)
    checked_at = db.Column(db.DateTime(timezone=True), nullable=True)
    checked_by = db.Column(db.String(120), nullable=True)
    note = db.Column(db.Text, nullable=True)
    display_order = db.Column(db.Integer, nullable=False, default=0)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    incident = db.relationship("ExamSessionIncident", backref=db.backref("checklist_items", lazy=True, cascade="all, delete-orphan"))


class ExamSessionIncidentEvent(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    incident_id = db.Column(db.Integer, db.ForeignKey("exam_session_incident.id"), nullable=False, index=True)
    event_type = db.Column(db.String(60), nullable=False, default="updated", index=True)
    previous_status = db.Column(db.String(30), nullable=True)
    new_status = db.Column(db.String(30), nullable=True)
    previous_severity = db.Column(db.String(20), nullable=True)
    new_severity = db.Column(db.String(20), nullable=True)
    note = db.Column(db.Text, nullable=True)
    evidence_url = db.Column(db.String(500), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    created_by = db.Column(db.String(120), nullable=True)

    incident = db.relationship("ExamSessionIncident", backref=db.backref("events", lazy=True, cascade="all, delete-orphan"))


class ExamSessionIncidentImpactReview(db.Model):
    __table_args__ = (
        db.UniqueConstraint("incident_id", "impact_key", name="uq_incident_impact_review"),
    )

    id = db.Column(db.Integer, primary_key=True)
    incident_id = db.Column(db.Integer, db.ForeignKey("exam_session_incident.id"), nullable=False, index=True)
    impact_key = db.Column(db.String(120), nullable=False, index=True)
    affected_area = db.Column(db.String(80), nullable=False, index=True)
    status = db.Column(db.String(30), nullable=False, default="Review suggested", index=True)
    note = db.Column(db.Text, nullable=True)
    reviewed_at = db.Column(db.DateTime(timezone=True), nullable=True)
    reviewed_by = db.Column(db.String(120), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    incident = db.relationship("ExamSessionIncident", backref=db.backref("impact_reviews", lazy=True, cascade="all, delete-orphan"))


class ExamSessionIncidentReviewFlag(db.Model):
    __table_args__ = (
        db.UniqueConstraint("incident_id", "impact_key", "affected_area", name="uq_incident_review_flag"),
    )

    id = db.Column(db.Integer, primary_key=True)
    exam_session_id = db.Column(db.Integer, db.ForeignKey("exam_session.id"), nullable=False, index=True)
    incident_id = db.Column(db.Integer, db.ForeignKey("exam_session_incident.id"), nullable=False, index=True)
    impact_review_id = db.Column(db.Integer, db.ForeignKey("exam_session_incident_impact_review.id"), nullable=True, index=True)
    impact_key = db.Column(db.String(120), nullable=False, index=True)
    affected_area = db.Column(db.String(80), nullable=False, index=True)
    status = db.Column(db.String(30), nullable=False, default="Needs review", index=True)
    reason = db.Column(db.Text, nullable=True)
    note = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )
    created_by = db.Column(db.String(120), nullable=True)
    reviewed_at = db.Column(db.DateTime(timezone=True), nullable=True)
    reviewed_by = db.Column(db.String(120), nullable=True)
    dismissed_at = db.Column(db.DateTime(timezone=True), nullable=True)
    dismissed_by = db.Column(db.String(120), nullable=True)

    exam_session = db.relationship("ExamSession", backref=db.backref("incident_review_flags", lazy=True, cascade="all, delete-orphan"))
    incident = db.relationship("ExamSessionIncident", backref=db.backref("review_flags", lazy=True, cascade="all, delete-orphan"))
    impact_review = db.relationship("ExamSessionIncidentImpactReview", backref=db.backref("review_flags", lazy=True))


class ExamSessionPackageUnit(db.Model):
    __table_args__ = (
        db.UniqueConstraint("exam_session_id", "room_name", "module_name", name="uq_exam_session_package_unit_room_module"),
    )

    id = db.Column(db.Integer, primary_key=True)
    exam_session_id = db.Column(db.Integer, db.ForeignKey("exam_session.id"), nullable=False, index=True)
    room_name = db.Column(db.String(160), nullable=False, index=True)
    module_name = db.Column(db.String(120), nullable=False, index=True)
    expected_candidate_count = db.Column(db.Integer, nullable=True)
    actual_label_count = db.Column(db.Integer, nullable=True)
    has_nep_candidates = db.Column(db.Boolean, nullable=False, default=False)
    status = db.Column(db.String(40), nullable=False, default="Not started", index=True)
    responsible_department = db.Column(db.String(40), nullable=False, default="LOGISTICS", index=True)
    package_deadline = db.Column(db.Date, nullable=True, index=True)
    note = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    exam_session = db.relationship("ExamSession", backref=db.backref("package_units", lazy=True))


class ExamSessionPackageChecklistItem(db.Model):
    __table_args__ = (
        db.UniqueConstraint("package_unit_id", "phase", "item_key", name="uq_package_unit_phase_item"),
        db.UniqueConstraint("exam_session_id", "phase", "item_key", name="uq_package_session_phase_item"),
    )

    id = db.Column(db.Integer, primary_key=True)
    package_unit_id = db.Column(db.Integer, db.ForeignKey("exam_session_package_unit.id"), nullable=True, index=True)
    exam_session_id = db.Column(db.Integer, db.ForeignKey("exam_session.id"), nullable=True, index=True)
    scope = db.Column(db.String(20), nullable=False, default="UNIT", index=True)
    phase = db.Column(db.String(30), nullable=False, index=True)
    item_key = db.Column(db.String(80), nullable=False, index=True)
    label = db.Column(db.String(240), nullable=False)
    description = db.Column(db.Text, nullable=True)
    is_required = db.Column(db.Boolean, nullable=False, default=True)
    is_checked = db.Column(db.Boolean, nullable=False, default=False)
    checked_at = db.Column(db.DateTime(timezone=True), nullable=True)
    checked_by = db.Column(db.String(120), nullable=True)
    note = db.Column(db.Text, nullable=True)
    display_order = db.Column(db.Integer, nullable=False, default=0)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    package_unit = db.relationship("ExamSessionPackageUnit", backref=db.backref("checklist_items", lazy=True, cascade="all, delete-orphan"))
    exam_session = db.relationship("ExamSession", backref=db.backref("package_session_checklist_items", lazy=True))


class ExamSessionPackageEvent(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    package_unit_id = db.Column(db.Integer, db.ForeignKey("exam_session_package_unit.id"), nullable=False, index=True)
    event_type = db.Column(db.String(60), nullable=False, index=True)
    previous_status = db.Column(db.String(40), nullable=True)
    new_status = db.Column(db.String(40), nullable=True)
    note = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    created_by = db.Column(db.String(120), nullable=True)

    package_unit = db.relationship("ExamSessionPackageUnit", backref=db.backref("events", lazy=True, cascade="all, delete-orphan"))


class ExamSessionShipmentBundle(db.Model):
    __table_args__ = (
        db.UniqueConstraint("bundle_year", "bundle_sequence", name="uq_shipment_bundle_year_sequence"),
        db.UniqueConstraint("bundle_number", name="uq_shipment_bundle_number"),
    )

    id = db.Column(db.Integer, primary_key=True)
    bundle_number = db.Column(db.String(20), nullable=True, unique=True, index=True)
    bundle_sequence = db.Column(db.Integer, nullable=True, index=True)
    bundle_year = db.Column(db.Integer, nullable=True, index=True)
    auto_managed = db.Column(db.Boolean, nullable=False, default=False, index=True)
    supervisor_staff_id = db.Column(db.Integer, db.ForeignKey("academic_staff.id"), nullable=False, index=True)
    delivery_address = db.Column(db.String(500), nullable=False)
    delivery_city = db.Column(db.String(120), nullable=True, index=True)
    delivery_province = db.Column(db.String(120), nullable=True, index=True)
    delivery_option = db.Column(db.String(60), nullable=False, default="", index=True)
    courier = db.Column(db.String(120), nullable=False, default="Correo Argentino", index=True)
    tracking_number = db.Column(db.String(160), nullable=True, index=True)
    shipping_label_url = db.Column(db.String(500), nullable=True)
    status = db.Column(db.String(60), nullable=False, default="Preparing bundle", index=True)
    dispatch_due_at = db.Column(db.Date, nullable=True, index=True)
    dispatched_at = db.Column(db.DateTime(timezone=True), nullable=True)
    delivered_at = db.Column(db.DateTime(timezone=True), nullable=True)
    recipient_reviewed_at = db.Column(db.DateTime(timezone=True), nullable=True)
    split_from_bundle_id = db.Column(db.Integer, db.ForeignKey("exam_session_shipment_bundle.id"), nullable=True, index=True)
    auto_split_at = db.Column(db.DateTime(timezone=True), nullable=True)
    responsible_department = db.Column(db.String(40), nullable=False, default="LOGISTICS", index=True)
    note = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )
    created_by = db.Column(db.String(120), nullable=True)
    updated_by = db.Column(db.String(120), nullable=True)

    supervisor = db.relationship("AcademicStaff", backref=db.backref("shipment_bundles", lazy=True))
    split_from_bundle = db.relationship("ExamSessionShipmentBundle", remote_side=[id])


class ExamSessionShipmentBundleSession(db.Model):
    __table_args__ = (
        db.UniqueConstraint("bundle_id", "exam_session_id", name="uq_shipment_bundle_session"),
        db.UniqueConstraint("exam_session_id", name="uq_shipment_session_active_bundle"),
    )

    id = db.Column(db.Integer, primary_key=True)
    bundle_id = db.Column(db.Integer, db.ForeignKey("exam_session_shipment_bundle.id"), nullable=False, index=True)
    exam_session_id = db.Column(db.Integer, db.ForeignKey("exam_session.id"), nullable=False, index=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

    bundle = db.relationship("ExamSessionShipmentBundle", backref=db.backref("session_links", lazy=True, cascade="all, delete-orphan"))
    exam_session = db.relationship("ExamSession", backref=db.backref("shipment_bundle_links", lazy=True))


class ShipmentRecipientReassignment(db.Model):
    """Latest recipient change; the original bundle is snapshotted even if removed."""
    exam_session_id = db.Column(db.Integer, db.ForeignKey('exam_session.id'), primary_key=True)
    bundle_id = db.Column(db.Integer, db.ForeignKey('exam_session_shipment_bundle.id'), nullable=False, index=True)
    status = db.Column(db.String(30), nullable=False, default='pending', index=True)
    snapshot_json = db.Column(db.Text, nullable=False)
    target_created = db.Column(db.Boolean, nullable=False, default=False)
    revision = db.Column(db.Integer, nullable=False, default=1)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    resolved_at = db.Column(db.DateTime(timezone=True))
    resolved_by = db.Column(db.String(120))
    bundle = db.relationship('ExamSessionShipmentBundle')
    exam_session = db.relationship('ExamSession', backref=db.backref('shipment_reassignment', uselist=False, cascade='all, delete-orphan'))
    __mapper_args__ = {'version_id_col': revision}


class ExamSessionShipmentChecklistItem(db.Model):
    __table_args__ = (
        db.UniqueConstraint("bundle_id", "item_key", name="uq_shipment_bundle_item"),
    )

    id = db.Column(db.Integer, primary_key=True)
    bundle_id = db.Column(db.Integer, db.ForeignKey("exam_session_shipment_bundle.id"), nullable=False, index=True)
    item_key = db.Column(db.String(80), nullable=False, index=True)
    label = db.Column(db.String(240), nullable=False)
    description = db.Column(db.Text, nullable=True)
    is_required = db.Column(db.Boolean, nullable=False, default=True)
    is_checked = db.Column(db.Boolean, nullable=False, default=False)
    checked_at = db.Column(db.DateTime(timezone=True), nullable=True)
    checked_by = db.Column(db.String(120), nullable=True)
    note = db.Column(db.Text, nullable=True)
    display_order = db.Column(db.Integer, nullable=False, default=0)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    bundle = db.relationship("ExamSessionShipmentBundle", backref=db.backref("checklist_items", lazy=True, cascade="all, delete-orphan"))


class ExamSessionShipmentEvent(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    bundle_id = db.Column(db.Integer, db.ForeignKey("exam_session_shipment_bundle.id"), nullable=False, index=True)
    event_type = db.Column(db.String(80), nullable=False, index=True)
    previous_status = db.Column(db.String(60), nullable=True)
    new_status = db.Column(db.String(60), nullable=True)
    note = db.Column(db.Text, nullable=True)
    tracking_number = db.Column(db.String(160), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    created_by = db.Column(db.String(120), nullable=True)

    bundle = db.relationship("ExamSessionShipmentBundle", backref=db.backref("events", lazy=True, cascade="all, delete-orphan"))


class ExamSessionScheduleEvent(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    workflow_id = db.Column(db.Integer, db.ForeignKey("exam_session_schedule_workflow.id"), nullable=False, index=True)
    previous_status = db.Column(db.String(40), nullable=False)
    new_status = db.Column(db.String(40), nullable=False)
    note = db.Column(db.Text, nullable=True)
    approval_notification_acknowledged = db.Column(db.Boolean, nullable=False, default=False)
    due_at = db.Column(db.Date, nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    created_by = db.Column(db.String(120), nullable=True)

    workflow = db.relationship("ExamSessionScheduleWorkflow", backref=db.backref("events", lazy=True, cascade="all, delete-orphan"))


class ExamSessionStaffingEvent(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    exam_session_id = db.Column(db.Integer, db.ForeignKey("exam_session.id"), nullable=False, index=True)
    assignment_type = db.Column(db.String(40), nullable=False, index=True)
    assignment_id = db.Column(db.Integer, nullable=False, index=True)
    role = db.Column(db.String(80), nullable=True)
    staff_member_name = db.Column(db.String(160), nullable=True)
    previous_status = db.Column(db.String(40), nullable=False)
    new_status = db.Column(db.String(40), nullable=False)
    note = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    created_by = db.Column(db.String(120), nullable=True)

    exam_session = db.relationship("ExamSession", backref=db.backref("staffing_events", lazy=True, cascade="all, delete-orphan"))


class StaffPayment(db.Model):
    __table_args__ = (
        db.UniqueConstraint("member_id", "year", name="uq_staff_payment_member_year"),
    )

    id = db.Column(db.Integer, primary_key=True)
    member_id = db.Column(db.Integer, db.ForeignKey("academic_staff.id"), nullable=False, index=True)
    year = db.Column(db.Integer, nullable=False, index=True)
    invoice_verified = db.Column(db.Boolean, nullable=False, default=False)
    payment_completed = db.Column(db.Boolean, nullable=False, default=False)
    status = db.Column(db.String(20), nullable=False, default="Pending", index=True)
    created_on = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_on = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    member = db.relationship("AcademicStaff", backref=db.backref("staff_payments", lazy=True))


class ExamSessionSupervisorAssignment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    exam_session_id = db.Column(db.Integer, db.ForeignKey("exam_session.id"), nullable=False, index=True)
    non_available_member_ids = db.Column(db.Text, nullable=False, default="[]")
    team_member_id = db.Column(db.Integer, db.ForeignKey("academic_staff.id"), nullable=True, index=True)
    potential_entry_id = db.Column(db.Integer, db.ForeignKey("potential_entry.id"), nullable=True, index=True)
    participation_status = db.Column(db.String(40), nullable=False, default="Pending", index=True)
    final_confirmation_sent = db.Column(db.Boolean, nullable=False, default=False)
    staffing_role_check_verified = db.Column(db.Boolean, nullable=False, default=False)
    staffing_status_due_at = db.Column(db.Date, nullable=True, index=True)
    staffing_status_due_stage = db.Column(db.String(40), nullable=True, index=True)
    staffing_status_due_started_at = db.Column(db.DateTime(timezone=True), nullable=True)
    logistics_enabled = db.Column(db.Boolean, nullable=False, default=False)
    logistics_type = db.Column(db.String(40), nullable=False, default="", index=True)
    is_remote = db.Column(db.Boolean, nullable=False, default=False, index=True)
    is_shipment_recipient = db.Column(db.Boolean, nullable=False, default=False, index=True)
    manual_fee_override = db.Column(db.Boolean, nullable=False, default=False)
    km = db.Column(db.Integer, nullable=True)
    start_time = db.Column(db.String(5), nullable=True)
    end_time = db.Column(db.String(5), nullable=True)
    time_ranges = db.Column(db.Text, nullable=True)
    role_fee = db.Column(db.String(80), nullable=True)
    role_fee_currency = db.Column(db.String(3), nullable=True)
    role_fee_base_value = db.Column(db.String(40), nullable=True)
    role_fee_unit = db.Column(db.String(30), nullable=True)
    role_fee_last_calculated_on = db.Column(db.DateTime(timezone=True), nullable=True)
    role_fee_last_recalculated_on = db.Column(db.DateTime(timezone=True), nullable=True)
    device_dep = db.Column(db.String(80), nullable=True)
    device_dep_currency = db.Column(db.String(3), nullable=True)
    device_dep_base_value = db.Column(db.String(40), nullable=True)
    device_dep_unit = db.Column(db.String(30), nullable=True)
    device_dep_last_calculated_on = db.Column(db.DateTime(timezone=True), nullable=True)
    device_dep_last_recalculated_on = db.Column(db.DateTime(timezone=True), nullable=True)
    commuting = db.Column(db.String(80), nullable=True)
    commuting_currency = db.Column(db.String(3), nullable=True)
    commuting_base_value = db.Column(db.String(40), nullable=True)
    commuting_unit = db.Column(db.String(30), nullable=True)
    commuting_last_calculated_on = db.Column(db.DateTime(timezone=True), nullable=True)
    commuting_last_recalculated_on = db.Column(db.DateTime(timezone=True), nullable=True)
    fuel = db.Column(db.String(80), nullable=True)
    fuel_enabled = db.Column(db.Boolean, nullable=False, default=False)
    fuel_currency = db.Column(db.String(3), nullable=True)
    fuel_base_value = db.Column(db.String(40), nullable=True)
    fuel_unit = db.Column(db.String(30), nullable=True)
    fuel_last_calculated_on = db.Column(db.DateTime(timezone=True), nullable=True)
    fuel_last_recalculated_on = db.Column(db.DateTime(timezone=True), nullable=True)
    vehicle_dep = db.Column(db.String(80), nullable=True)
    vehicle_dep_currency = db.Column(db.String(3), nullable=True)
    vehicle_dep_base_value = db.Column(db.String(40), nullable=True)
    vehicle_dep_unit = db.Column(db.String(30), nullable=True)
    vehicle_dep_last_calculated_on = db.Column(db.DateTime(timezone=True), nullable=True)
    vehicle_dep_last_recalculated_on = db.Column(db.DateTime(timezone=True), nullable=True)
    seniority_fee = db.Column(db.String(80), nullable=True)
    seniority_applied = db.Column(db.Boolean, nullable=False, default=False)
    seniority_percentage = db.Column(db.String(10), nullable=True)
    seniority_currency = db.Column(db.String(3), nullable=True)
    seniority_last_calculated_on = db.Column(db.DateTime(timezone=True), nullable=True)
    seniority_last_recalculated_on = db.Column(db.DateTime(timezone=True), nullable=True)
    fee_frozen_on = db.Column(db.DateTime(timezone=True), nullable=True)
    fee_frozen_status = db.Column(db.String(40), nullable=True)
    created_on = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_on = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    exam_session = db.relationship("ExamSession", backref=db.backref("supervisor_assignments", lazy=True))
    team_member = db.relationship("AcademicStaff", foreign_keys=[team_member_id])
    potential_entry = db.relationship("PotentialEntry", foreign_keys=[potential_entry_id])

    def non_available_ids(self):
        try:
            return [
                int(value)
                for value in json.loads(self.non_available_member_ids or "[]")
                if str(value).isdigit()
            ]
        except (TypeError, ValueError, json.JSONDecodeError):
            return []

    def non_available_refs(self):
        try:
            values = json.loads(self.non_available_member_ids or "[]")
        except (TypeError, ValueError, json.JSONDecodeError):
            return []
        refs = []
        for value in values:
            text = str(value).strip()
            if text.isdigit():
                refs.append(text)
            elif text.startswith("staff:") or text.startswith("potential:"):
                refs.append(text)
        return refs

    def time_ranges_list(self):
        try:
            ranges = json.loads(self.time_ranges or "[]")
        except (TypeError, ValueError, json.JSONDecodeError):
            ranges = []
        clean_ranges = [
            {
                "start": (item.get("start") or "").strip(),
                "end": (item.get("end") or "").strip(),
            }
            for item in ranges
            if isinstance(item, dict)
        ]
        if clean_ranges:
            return clean_ranges
        if self.start_time or self.end_time:
            return [{"start": self.start_time or "", "end": self.end_time or ""}]
        return [{"start": "", "end": ""}]


class ExamSessionExaminerAssignment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    exam_session_id = db.Column(db.Integer, db.ForeignKey("exam_session.id"), nullable=False, index=True)
    non_available_member_ids = db.Column(db.Text, nullable=False, default="[]")
    team_member_id = db.Column(db.Integer, db.ForeignKey("academic_staff.id"), nullable=True, index=True)
    potential_entry_id = db.Column(db.Integer, db.ForeignKey("potential_entry.id"), nullable=True, index=True)
    participation_status = db.Column(db.String(40), nullable=False, default="Pending", index=True)
    final_confirmation_sent = db.Column(db.Boolean, nullable=False, default=False)
    staffing_role_check_verified = db.Column(db.Boolean, nullable=False, default=False)
    staffing_status_due_at = db.Column(db.Date, nullable=True, index=True)
    staffing_status_due_stage = db.Column(db.String(40), nullable=True, index=True)
    staffing_status_due_started_at = db.Column(db.DateTime(timezone=True), nullable=True)
    logistics_enabled = db.Column(db.Boolean, nullable=False, default=False)
    logistics_type = db.Column(db.String(40), nullable=False, default="", index=True)
    is_shipment_recipient = db.Column(db.Boolean, nullable=False, default=False, index=True)
    manual_fee_override = db.Column(db.Boolean, nullable=False, default=False)
    km = db.Column(db.Integer, nullable=True)
    start_time = db.Column(db.String(5), nullable=True)
    end_time = db.Column(db.String(5), nullable=True)
    time_ranges = db.Column(db.Text, nullable=True)
    role_fee = db.Column(db.String(80), nullable=True)
    role_fee_currency = db.Column(db.String(3), nullable=True)
    role_fee_base_value = db.Column(db.String(40), nullable=True)
    role_fee_unit = db.Column(db.String(30), nullable=True)
    role_fee_last_calculated_on = db.Column(db.DateTime(timezone=True), nullable=True)
    role_fee_last_recalculated_on = db.Column(db.DateTime(timezone=True), nullable=True)
    device_dep = db.Column(db.String(80), nullable=True)
    device_dep_currency = db.Column(db.String(3), nullable=True)
    device_dep_base_value = db.Column(db.String(40), nullable=True)
    device_dep_unit = db.Column(db.String(30), nullable=True)
    device_dep_last_calculated_on = db.Column(db.DateTime(timezone=True), nullable=True)
    device_dep_last_recalculated_on = db.Column(db.DateTime(timezone=True), nullable=True)
    commuting = db.Column(db.String(80), nullable=True)
    commuting_currency = db.Column(db.String(3), nullable=True)
    commuting_base_value = db.Column(db.String(40), nullable=True)
    commuting_unit = db.Column(db.String(30), nullable=True)
    commuting_last_calculated_on = db.Column(db.DateTime(timezone=True), nullable=True)
    commuting_last_recalculated_on = db.Column(db.DateTime(timezone=True), nullable=True)
    fuel = db.Column(db.String(80), nullable=True)
    fuel_enabled = db.Column(db.Boolean, nullable=False, default=False)
    fuel_currency = db.Column(db.String(3), nullable=True)
    fuel_base_value = db.Column(db.String(40), nullable=True)
    fuel_unit = db.Column(db.String(30), nullable=True)
    fuel_last_calculated_on = db.Column(db.DateTime(timezone=True), nullable=True)
    fuel_last_recalculated_on = db.Column(db.DateTime(timezone=True), nullable=True)
    vehicle_dep = db.Column(db.String(80), nullable=True)
    vehicle_dep_currency = db.Column(db.String(3), nullable=True)
    vehicle_dep_base_value = db.Column(db.String(40), nullable=True)
    vehicle_dep_unit = db.Column(db.String(30), nullable=True)
    vehicle_dep_last_calculated_on = db.Column(db.DateTime(timezone=True), nullable=True)
    vehicle_dep_last_recalculated_on = db.Column(db.DateTime(timezone=True), nullable=True)
    seniority_fee = db.Column(db.String(80), nullable=True)
    seniority_applied = db.Column(db.Boolean, nullable=False, default=False)
    seniority_percentage = db.Column(db.String(10), nullable=True)
    seniority_currency = db.Column(db.String(3), nullable=True)
    seniority_last_calculated_on = db.Column(db.DateTime(timezone=True), nullable=True)
    seniority_last_recalculated_on = db.Column(db.DateTime(timezone=True), nullable=True)
    fee_frozen_on = db.Column(db.DateTime(timezone=True), nullable=True)
    fee_frozen_status = db.Column(db.String(40), nullable=True)
    created_on = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_on = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    exam_session = db.relationship("ExamSession", backref=db.backref("examiner_assignments", lazy=True))
    team_member = db.relationship("AcademicStaff", foreign_keys=[team_member_id])
    potential_entry = db.relationship("PotentialEntry", foreign_keys=[potential_entry_id])

    def non_available_ids(self):
        try:
            return [
                int(value)
                for value in json.loads(self.non_available_member_ids or "[]")
                if str(value).isdigit()
            ]
        except (TypeError, ValueError, json.JSONDecodeError):
            return []

    def non_available_refs(self):
        try:
            values = json.loads(self.non_available_member_ids or "[]")
        except (TypeError, ValueError, json.JSONDecodeError):
            return []
        refs = []
        for value in values:
            text = str(value).strip()
            if text.isdigit():
                refs.append(text)
            elif text.startswith("staff:") or text.startswith("potential:"):
                refs.append(text)
        return refs

    def time_ranges_list(self):
        try:
            ranges = json.loads(self.time_ranges or "[]")
        except (TypeError, ValueError, json.JSONDecodeError):
            ranges = []
        clean_ranges = [
            {
                "start": (item.get("start") or "").strip(),
                "end": (item.get("end") or "").strip(),
            }
            for item in ranges
            if isinstance(item, dict)
        ]
        if clean_ranges:
            return clean_ranges
        if self.start_time or self.end_time:
            return [{"start": self.start_time or "", "end": self.end_time or ""}]
        return [{"start": "", "end": ""}]


class ExamSessionInternAssignment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    exam_session_id = db.Column(db.Integer, db.ForeignKey("exam_session.id"), nullable=False, index=True)
    non_available_member_ids = db.Column(db.Text, nullable=False, default="[]")
    team_member_id = db.Column(db.Integer, db.ForeignKey("academic_staff.id"), nullable=True, index=True)
    potential_entry_id = db.Column(db.Integer, db.ForeignKey("potential_entry.id"), nullable=True, index=True)
    participation_status = db.Column(db.String(40), nullable=False, default="Pending", index=True)
    final_confirmation_sent = db.Column(db.Boolean, nullable=False, default=False)
    staffing_role_check_verified = db.Column(db.Boolean, nullable=False, default=False)
    staffing_status_due_at = db.Column(db.Date, nullable=True, index=True)
    staffing_status_due_stage = db.Column(db.String(40), nullable=True, index=True)
    staffing_status_due_started_at = db.Column(db.DateTime(timezone=True), nullable=True)
    logistics_enabled = db.Column(db.Boolean, nullable=False, default=False)
    logistics_type = db.Column(db.String(40), nullable=False, default="Does not apply", index=True)
    is_shipment_recipient = db.Column(db.Boolean, nullable=False, default=False, index=True)
    manual_fee_override = db.Column(db.Boolean, nullable=False, default=False)
    km = db.Column(db.Integer, nullable=True)
    start_time = db.Column(db.String(5), nullable=True)
    end_time = db.Column(db.String(5), nullable=True)
    time_ranges = db.Column(db.Text, nullable=True)
    role_fee = db.Column(db.String(80), nullable=True)
    role_fee_currency = db.Column(db.String(3), nullable=True)
    role_fee_base_value = db.Column(db.String(40), nullable=True)
    role_fee_unit = db.Column(db.String(30), nullable=True)
    role_fee_last_calculated_on = db.Column(db.DateTime(timezone=True), nullable=True)
    role_fee_last_recalculated_on = db.Column(db.DateTime(timezone=True), nullable=True)
    device_dep = db.Column(db.String(80), nullable=True)
    device_dep_currency = db.Column(db.String(3), nullable=True)
    device_dep_base_value = db.Column(db.String(40), nullable=True)
    device_dep_unit = db.Column(db.String(30), nullable=True)
    device_dep_last_calculated_on = db.Column(db.DateTime(timezone=True), nullable=True)
    device_dep_last_recalculated_on = db.Column(db.DateTime(timezone=True), nullable=True)
    commuting = db.Column(db.String(80), nullable=True)
    commuting_currency = db.Column(db.String(3), nullable=True)
    commuting_base_value = db.Column(db.String(40), nullable=True)
    commuting_unit = db.Column(db.String(30), nullable=True)
    commuting_last_calculated_on = db.Column(db.DateTime(timezone=True), nullable=True)
    commuting_last_recalculated_on = db.Column(db.DateTime(timezone=True), nullable=True)
    fuel = db.Column(db.String(80), nullable=True)
    fuel_enabled = db.Column(db.Boolean, nullable=False, default=False)
    fuel_currency = db.Column(db.String(3), nullable=True)
    fuel_base_value = db.Column(db.String(40), nullable=True)
    fuel_unit = db.Column(db.String(30), nullable=True)
    fuel_last_calculated_on = db.Column(db.DateTime(timezone=True), nullable=True)
    fuel_last_recalculated_on = db.Column(db.DateTime(timezone=True), nullable=True)
    vehicle_dep = db.Column(db.String(80), nullable=True)
    vehicle_dep_currency = db.Column(db.String(3), nullable=True)
    vehicle_dep_base_value = db.Column(db.String(40), nullable=True)
    vehicle_dep_unit = db.Column(db.String(30), nullable=True)
    vehicle_dep_last_calculated_on = db.Column(db.DateTime(timezone=True), nullable=True)
    vehicle_dep_last_recalculated_on = db.Column(db.DateTime(timezone=True), nullable=True)
    seniority_fee = db.Column(db.String(80), nullable=True)
    seniority_applied = db.Column(db.Boolean, nullable=False, default=False)
    seniority_percentage = db.Column(db.String(10), nullable=True)
    seniority_currency = db.Column(db.String(3), nullable=True)
    seniority_last_calculated_on = db.Column(db.DateTime(timezone=True), nullable=True)
    seniority_last_recalculated_on = db.Column(db.DateTime(timezone=True), nullable=True)
    fee_frozen_on = db.Column(db.DateTime(timezone=True), nullable=True)
    fee_frozen_status = db.Column(db.String(40), nullable=True)
    created_on = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_on = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    exam_session = db.relationship("ExamSession", backref=db.backref("intern_assignments", lazy=True))
    team_member = db.relationship("AcademicStaff", foreign_keys=[team_member_id])
    potential_entry = db.relationship("PotentialEntry", foreign_keys=[potential_entry_id])

    def non_available_ids(self):
        try:
            return [
                int(value)
                for value in json.loads(self.non_available_member_ids or "[]")
                if str(value).isdigit()
            ]
        except (TypeError, ValueError, json.JSONDecodeError):
            return []

    def non_available_refs(self):
        try:
            values = json.loads(self.non_available_member_ids or "[]")
        except (TypeError, ValueError, json.JSONDecodeError):
            return []
        refs = []
        for value in values:
            text = str(value).strip()
            if text.isdigit():
                refs.append(text)
            elif text.startswith("staff:") or text.startswith("potential:"):
                refs.append(text)
        return refs

    def time_ranges_list(self):
        try:
            ranges = json.loads(self.time_ranges or "[]")
        except (TypeError, ValueError, json.JSONDecodeError):
            ranges = []
        clean_ranges = [
            {
                "start": (item.get("start") or "").strip(),
                "end": (item.get("end") or "").strip(),
            }
            for item in ranges
            if isinstance(item, dict)
        ]
        if clean_ranges:
            return clean_ranges
        if self.start_time or self.end_time:
            return [{"start": self.start_time or "", "end": self.end_time or ""}]
        return [{"start": "", "end": ""}]


class ExamSessionMonthlyRegistration(db.Model):
    __table_args__ = (
        db.UniqueConstraint("exam_session_id", "month", "module", name="uq_exam_session_month_module"),
    )

    id = db.Column(db.Integer, primary_key=True)
    exam_session_id = db.Column(db.Integer, db.ForeignKey("exam_session.id"), nullable=False, index=True)
    month = db.Column(db.Integer, nullable=False, index=True)
    module = db.Column(db.String(80), nullable=False, index=True)
    registration_number = db.Column(db.Integer, nullable=False, default=0)
    created_on = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_on = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    exam_session = db.relationship("ExamSession", backref=db.backref("monthly_registrations", lazy=True))


class ExamSessionMonthlyCandidateTotal(db.Model):
    __table_args__ = (
        db.UniqueConstraint("exam_session_id", "month", name="uq_exam_session_month_candidate_total"),
    )

    id = db.Column(db.Integer, primary_key=True)
    exam_session_id = db.Column(db.Integer, db.ForeignKey("exam_session.id"), nullable=False, index=True)
    month = db.Column(db.Integer, nullable=False, index=True)
    total_candidates = db.Column(db.Integer, nullable=False, default=0)
    created_on = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_on = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    exam_session = db.relationship("ExamSession", backref=db.backref("monthly_candidate_totals", lazy=True))


class ExamSessionLogistics(db.Model):
    __table_args__ = (
        db.UniqueConstraint("exam_session_id", name="uq_exam_session_logistics"),
    )

    id = db.Column(db.Integer, primary_key=True)
    exam_session_id = db.Column(db.Integer, db.ForeignKey("exam_session.id"), nullable=False, index=True)
    logistics_files_url = db.Column(db.String(500), nullable=True)
    logistics_planned = db.Column(db.Boolean, nullable=False, default=False)
    created_on = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_on = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    exam_session = db.relationship("ExamSession", backref=db.backref("logistics_config", uselist=False))


class ExamSessionLogisticsConcept(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    exam_session_id = db.Column(db.Integer, db.ForeignKey("exam_session.id"), nullable=False, index=True)
    status = db.Column(db.String(30), nullable=False, default="Pending", index=True)
    instructions_title = db.Column(db.String(200), nullable=False, default="")
    instructions_html = db.Column(db.Text, nullable=False, default="")
    provider_type_id = db.Column(db.Integer, db.ForeignKey("provider_type.id"), nullable=True, index=True)
    provider_id = db.Column(db.Integer, db.ForeignKey("provider.id"), nullable=True, index=True)
    provider = db.Column(db.String(160), nullable=False, default="", index=True)
    currency = db.Column(db.String(3), nullable=False, default="ARS", index=True)
    fee = db.Column(db.Integer, nullable=True)
    created_on = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_on = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    exam_session = db.relationship("ExamSession", backref=db.backref("logistics_concepts", lazy=True))
    provider_type = db.relationship("ProviderType", foreign_keys=[provider_type_id])
    provider_record = db.relationship("Provider", foreign_keys=[provider_id])
    provider_records = db.relationship(
        "Provider",
        secondary="exam_session_logistics_concept_provider",
        backref=db.backref("logistics_concept_links", lazy=True),
        order_by="Provider.name",
    )
    staff_members = db.relationship(
        "AcademicStaff",
        secondary="exam_session_logistics_concept_staff_member",
        backref=db.backref("logistics_concept_staff_links", lazy=True),
        order_by="AcademicStaff.full_name",
    )

    def provider_display_label(self):
        providers = list(self.provider_records or [])
        if providers:
            return ", ".join(provider.display_label for provider in providers)
        return self.provider or ""


class ExamSessionLogisticsConceptProvider(db.Model):
    __table_args__ = (
        db.UniqueConstraint(
            "logistics_concept_id",
            "provider_id",
            name="uq_logistics_concept_provider",
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    logistics_concept_id = db.Column(
        db.Integer,
        db.ForeignKey("exam_session_logistics_concept.id"),
        nullable=False,
        index=True,
    )
    provider_id = db.Column(db.Integer, db.ForeignKey("provider.id"), nullable=False, index=True)
    created_on = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))


class ExamSessionLogisticsConceptStaffMember(db.Model):
    __table_args__ = (
        db.UniqueConstraint(
            "logistics_concept_id",
            "staff_member_id",
            name="uq_logistics_concept_staff_member",
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    logistics_concept_id = db.Column(
        db.Integer,
        db.ForeignKey("exam_session_logistics_concept.id"),
        nullable=False,
        index=True,
    )
    staff_member_id = db.Column(db.Integer, db.ForeignKey("academic_staff.id"), nullable=False, index=True)
    created_on = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))


class ExamSessionLogisticsConceptNote(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    logistics_concept_id = db.Column(db.Integer, db.ForeignKey("exam_session_logistics_concept.id"), nullable=False, index=True)
    comment = db.Column(db.Text, nullable=False)
    created_by = db.Column(db.String(120), nullable=True)
    from_user_id = db.Column(db.Integer, db.ForeignKey("app_user.id"), nullable=True, index=True)
    from_full_name = db.Column(db.String(160), nullable=True)
    from_department = db.Column(db.String(40), nullable=True)
    to_user_id = db.Column(db.Integer, db.ForeignKey("app_user.id"), nullable=True, index=True)
    to_full_name = db.Column(db.String(160), nullable=True)
    to_department = db.Column(db.String(40), nullable=True)
    created_on = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_on = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    logistics_concept = db.relationship("ExamSessionLogisticsConcept", backref=db.backref("notes", lazy=True))


class PotentialEntry(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    status = db.Column(db.String(40), nullable=False, index=True)
    acceptance_status = db.Column(db.String(40), nullable=True)
    title = db.Column(db.String(120), nullable=True)
    full_name = db.Column(db.String(160), nullable=False, index=True)
    department = db.Column(db.String(40), nullable=False, default="Admissions", index=True)
    seniority = db.Column(db.Boolean, nullable=False, default=False)
    acceptance_roles = db.Column(db.Text, nullable=True)
    phone = db.Column(db.String(80), nullable=True)
    email = db.Column(db.String(160), nullable=True, index=True)
    has_car = db.Column(db.String(10), nullable=True)
    started_in = db.Column(db.String(4), nullable=True)
    full_address_google_maps = db.Column(db.String(500), nullable=True)
    city = db.Column(db.String(120), nullable=True, index=True)
    province = db.Column(db.String(120), nullable=True, index=True)
    country = db.Column(db.String(120), nullable=True)
    cv = db.Column(db.String(500), nullable=True)
    profile_picture = db.Column(db.String(500), nullable=True)
    account_id = db.Column(db.String(120), nullable=True)
    account_owner = db.Column(db.String(160), nullable=True)
    account_owner_id = db.Column(db.String(120), nullable=True)
    interview_date = db.Column(db.String(10), nullable=True)
    interview_time = db.Column(db.String(8), nullable=True)
    platform = db.Column(db.String(20), nullable=True)
    interviewer = db.Column(db.String(220), nullable=True)
    interview = db.Column(db.Text, nullable=True)
    cv_review_interview_options = db.Column(db.Text, nullable=True)
    interview_invitation_sent = db.Column(db.Boolean, nullable=False, default=False, index=True)
    interview_no_show = db.Column(db.Boolean, nullable=False, default=False, index=True)
    entry_added_in_sessions_pre_confirmation = db.Column(db.Boolean, nullable=False, default=False, index=True)
    reactivation_date = db.Column(db.String(10), nullable=True)
    entry_accepted_notes_checked = db.Column(db.Boolean, nullable=False, default=False, index=True)
    entry_accepted_email_sent = db.Column(db.Boolean, nullable=False, default=False, index=True)
    entry_accepted_whatsapp_sent = db.Column(db.Boolean, nullable=False, default=False, index=True)
    entry_accepted_pre_confirmation_sent = db.Column(db.Boolean, nullable=False, default=False, index=True)
    onboarding_follow_up_choice = db.Column(db.String(20), nullable=True)
    onboarding_confirm_notes_checked = db.Column(db.Boolean, nullable=False, default=False, index=True)
    onboarding_confirm_examiner_assigned = db.Column(db.Boolean, nullable=False, default=False, index=True)
    onboarding_turn_down_sessions_removed = db.Column(db.Boolean, nullable=False, default=False, index=True)
    onboarding_turn_down_trainer_notified = db.Column(db.Boolean, nullable=False, default=False, index=True)
    induction_session_status = db.Column(db.String(20), nullable=True)
    exam_session_participation_statuses_pre_confirmed = db.Column(db.Boolean, nullable=False, default=False, index=True)
    is_rejected = db.Column(db.Boolean, nullable=False, default=False, index=True)
    rejected_on = db.Column(db.DateTime(timezone=True), nullable=True)
    created_on = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_on = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    def roles_list(self):
        return [role.strip() for role in (self.acceptance_roles or "").split(",") if role.strip()]


class PotentialEntryNoteMention(db.Model):
    __tablename__ = "potential_entry_note_mention"
    __table_args__ = (
        db.UniqueConstraint("note_id", "to_user_id", name="uq_potential_note_recipient"),
    )

    id = db.Column(db.Integer, primary_key=True)
    note_id = db.Column(db.String(64), nullable=False, index=True)
    related_entity_type = db.Column(db.String(80), nullable=False, default="Potential entry", index=True)
    related_entity_id = db.Column(db.Integer, nullable=False, index=True)
    potential_entry_id = db.Column(
        db.Integer,
        db.ForeignKey("potential_entry.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    from_user_id = db.Column(db.Integer, db.ForeignKey("app_user.id"), nullable=True, index=True)
    from_full_name = db.Column(db.String(160), nullable=True)
    from_department = db.Column(db.String(40), nullable=True)
    to_user_id = db.Column(db.Integer, db.ForeignKey("app_user.id"), nullable=True, index=True)
    to_full_name = db.Column(db.String(160), nullable=True)
    to_department = db.Column(db.String(40), nullable=True)
    comment_text = db.Column(db.Text, nullable=False)
    is_read = db.Column(db.Boolean, nullable=False, default=False, index=True)
    read_by_user_id = db.Column(db.Integer, db.ForeignKey("app_user.id"), nullable=True, index=True)
    read_on = db.Column(db.DateTime(timezone=True), nullable=True)
    created_on = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_on = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    potential_entry = db.relationship("PotentialEntry", backref=db.backref("note_mentions", lazy=True, cascade="all, delete-orphan"))


class PotentialEntryPreassignedExamSession(db.Model):
    __tablename__ = "potential_entry_preassigned_exam_session"
    __table_args__ = (
        db.UniqueConstraint("potential_entry_id", "exam_session_id", name="uq_potential_entry_preassigned_session"),
    )

    id = db.Column(db.Integer, primary_key=True)
    potential_entry_id = db.Column(
        db.Integer,
        db.ForeignKey("potential_entry.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    exam_session_id = db.Column(db.Integer, nullable=False, index=True)
    created_on = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_on = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    potential_entry = db.relationship(
        "PotentialEntry",
        backref=db.backref("preassigned_exam_sessions", lazy=True, cascade="all, delete-orphan"),
    )


class PotentialEntryStatusTrack(db.Model):
    __tablename__ = "potential_entry_status_track"

    id = db.Column(db.Integer, primary_key=True)
    potential_entry_id = db.Column(
        db.Integer,
        db.ForeignKey("potential_entry.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    previous_status = db.Column(db.String(40), nullable=False)
    new_status = db.Column(db.String(40), nullable=False)
    changed_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), index=True)
    changed_by_user_id = db.Column(db.Integer, db.ForeignKey("app_user.id"), nullable=True, index=True)
    changed_by_full_name = db.Column(db.String(160), nullable=True)
    changed_by_department = db.Column(db.String(40), nullable=False, default="Unknown department")
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

    potential_entry = db.relationship(
        "PotentialEntry",
        backref=db.backref("status_tracks", lazy=True, cascade="all, delete-orphan"),
    )


class FinanceConcept(db.Model):
    __tablename__ = "finance_concept"
    __table_args__ = (
        db.CheckConstraint("applies_to IN ('Payments', 'Billing', 'Both')", name="ck_finance_concept_applies_to"),
    )

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False, unique=True, index=True)
    description = db.Column(db.Text, nullable=True)
    applies_to = db.Column(db.String(20), nullable=False, default="Both", index=True)
    is_active = db.Column(db.Boolean, nullable=False, default=True, index=True)
    display_order = db.Column(db.Integer, nullable=False, default=0, index=True)
    created_on = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_on = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )


class FinanceContact(db.Model):
    __tablename__ = "finance_contact"

    id = db.Column(db.Integer, primary_key=True)
    display_name = db.Column(db.String(180), nullable=False, index=True)
    default_concept_id = db.Column(db.Integer, db.ForeignKey("finance_concept.id"), nullable=True, index=True)
    email = db.Column(db.String(180), nullable=True)
    automatic_payment_notification = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    payment_notification_email = db.Column(db.String(254), nullable=True)
    payment_notification_language = db.Column(db.String(2), nullable=False, default='en', server_default='en')
    phone = db.Column(db.String(80), nullable=True)
    tax_id = db.Column(db.String(80), nullable=True)
    bank_name = db.Column(db.String(160), nullable=True)
    account_holder = db.Column(db.String(180), nullable=True)
    account_number = db.Column(db.String(180), nullable=True)
    alias = db.Column(db.String(120), nullable=True)
    default_currency = db.Column(db.String(10), nullable=True)
    default_payment_method = db.Column(db.String(40), nullable=True)
    notes = db.Column(db.Text, nullable=True)
    documentation_url = db.Column(db.String(500), nullable=True)
    is_active = db.Column(db.Boolean, nullable=False, default=True, index=True)
    created_on = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_on = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    default_concept = db.relationship("FinanceConcept")


class FinanceLinkFolder(db.Model):
    __tablename__ = "finance_link_folder"

    id = db.Column(db.Integer, primary_key=True)
    link_type = db.Column(db.String(80), nullable=False, index=True)
    link_url = db.Column(db.String(500), nullable=False)
    departments = db.Column(db.String(200), nullable=False, default="", index=True)
    created_on = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), index=True)
    updated_on = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    def departments_list(self):
        return [department.strip() for department in (self.departments or "").split(",") if department.strip()]


class FinanceClientContact(db.Model):
    __tablename__ = "finance_client_contact"

    id = db.Column(db.Integer, primary_key=True)
    display_name = db.Column(db.String(180), nullable=False, index=True)
    automatic_payment_notification = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    payment_notification_email = db.Column(db.String(254), nullable=True)
    payment_notification_language = db.Column(db.String(2), nullable=False, default='en', server_default='en')
    default_concept_id = db.Column(db.Integer, db.ForeignKey("finance_concept.id"), nullable=True, index=True)
    default_currency = db.Column(db.String(10), nullable=True)
    client_tax_id = db.Column(db.String(80), nullable=True)
    vat_status_invoice_type = db.Column(db.String(80), nullable=True)
    client_full_address = db.Column(db.String(500), nullable=True)
    notes = db.Column(db.Text, nullable=True)
    is_active = db.Column(db.Boolean, nullable=False, default=True, index=True)
    created_on = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_on = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    default_concept = db.relationship("FinanceConcept")


class PaymentRequest(db.Model):
    __tablename__ = "payment_request"
    __table_args__ = (
        db.UniqueConstraint("request_number", name="uq_payment_request_number"),
    )

    logistics_card_id = db.Column(db.Integer, db.ForeignKey("staff_logistics_card.id"), nullable=True, index=True)
    logistics_alert = db.Column(db.Text, nullable=False, default="", server_default="")
    id = db.Column(db.Integer, primary_key=True)
    request_number = db.Column(db.String(40), nullable=False, unique=True, index=True)
    requester_user_id = db.Column(db.Integer, db.ForeignKey("app_user.id"), nullable=True, index=True)
    requester_department = db.Column(db.String(40), nullable=True, index=True)
    description = db.Column(db.Text, nullable=False)
    concept_id = db.Column(db.Integer, db.ForeignKey("finance_concept.id"), nullable=False, index=True)
    logistics_concept_id = db.Column(db.Integer, db.ForeignKey("exam_session_logistics_concept.id"), nullable=True, index=True)
    concept_name_snapshot = db.Column(db.String(120), nullable=False)
    payee_contact_id = db.Column(db.Integer, db.ForeignKey("finance_contact.id"), nullable=True, index=True)
    payee_name_snapshot = db.Column(db.String(180), nullable=True)
    amount = db.Column(db.Numeric(14, 2), nullable=False)
    currency = db.Column(db.String(10), nullable=False, index=True)
    payment_method = db.Column(db.String(40), nullable=False)
    automatic_payment_notification = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    payment_notification_email = db.Column(db.String(254), nullable=True)
    payment_notification_language = db.Column(db.String(2), nullable=False, default='en', server_default='en')
    requested_payment_date = db.Column(db.Date, nullable=True, index=True)
    fixed_payment_date_required = db.Column(db.Boolean, nullable=False, default=False)
    scheduled_payment_date = db.Column(db.Date, nullable=True, index=True)
    payment_date_mode = db.Column(db.String(20), nullable=False, default="asap")
    management_approved_at = db.Column(db.DateTime(timezone=True), nullable=True)
    payment_completed_at = db.Column(db.DateTime(timezone=True), nullable=True)
    bank_details_snapshot = db.Column(db.Text, nullable=True)
    requester_comments = db.Column(db.Text, nullable=True)
    management_comments = db.Column(db.Text, nullable=True)
    finance_comments = db.Column(db.Text, nullable=True)
    supporting_documentation_url = db.Column(db.String(500), nullable=True)
    payment_proof_url = db.Column(db.String(500), nullable=True)
    status = db.Column(db.String(40), nullable=False, default="Submitted", index=True)
    visibility_mode = db.Column(db.String(40), nullable=False, default="Standard", index=True)
    visible_to_management = db.Column(db.Boolean, nullable=False, default=True)
    visible_to_finance = db.Column(db.Boolean, nullable=False, default=True)
    previous_status_before_hold = db.Column(db.String(40), nullable=True)
    hold_comment = db.Column(db.Text, nullable=True)
    hold_set_at = db.Column(db.DateTime(timezone=True), nullable=True)
    hold_set_by_user_id = db.Column(db.Integer, db.ForeignKey("app_user.id"), nullable=True)
    hold_set_by_department = db.Column(db.String(40), nullable=True)
    is_archived = db.Column(db.Boolean, nullable=False, default=False, index=True)
    archived_at = db.Column(db.DateTime(timezone=True), nullable=True)
    archived_by_user_id = db.Column(db.Integer, db.ForeignKey("app_user.id"), nullable=True)
    archived_by_department = db.Column(db.String(40), nullable=True)
    created_on = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), index=True)
    updated_on = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    requester = db.relationship("User", foreign_keys=[requester_user_id])
    concept = db.relationship("FinanceConcept")
    logistics_concept = db.relationship("ExamSessionLogisticsConcept", backref=db.backref("payment_requests", lazy=True))
    payee_contact = db.relationship("FinanceContact")


class FinanceSequence(db.Model):
    scope = db.Column(db.String(100), primary_key=True)
    last_value = db.Column(db.Integer, nullable=False)


class FinanceAgendaNotification(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    notice_key = db.Column(db.String(140), nullable=False, unique=True)
    category = db.Column(db.String(12), nullable=False)
    agenda_date = db.Column(db.Date, nullable=False, index=True)
    payload = db.Column(db.Text, nullable=False)
    status = db.Column(db.String(24), nullable=False, default="pending", index=True)
    gmail_message_id = db.Column(db.String(200), nullable=True)
    last_error = db.Column(db.String(250), nullable=True)
    sent_at = db.Column(db.DateTime(timezone=True), nullable=True)


class FinanceAgendaCoverage(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    agenda_date = db.Column(db.Date, nullable=False)
    request_kind = db.Column(db.String(12), nullable=False)
    request_id = db.Column(db.Integer, nullable=False)
    notification_id = db.Column(db.Integer, db.ForeignKey("finance_agenda_notification.id"), nullable=False)
    __table_args__ = (db.UniqueConstraint("agenda_date", "request_kind", "request_id"),)


class FinanceCompletionNotification(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    request_kind = db.Column(db.String(12), nullable=False)
    event_id = db.Column(db.Integer, nullable=False)
    request_id = db.Column(db.Integer, nullable=False)
    request_number = db.Column(db.String(80), nullable=False)
    requester_user_id = db.Column(db.Integer, db.ForeignKey("app_user.id"), nullable=True)
    recipient = db.Column(db.String(254), nullable=False)
    payload = db.Column(db.Text, nullable=False)
    status = db.Column(db.String(24), nullable=False, default="pending", index=True)
    gmail_message_id = db.Column(db.String(200), nullable=True)
    last_error = db.Column(db.String(250), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    sent_at = db.Column(db.DateTime(timezone=True), nullable=True)
    __table_args__ = (db.UniqueConstraint("request_kind", "event_id"),)


class PayeePaymentNotification(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    payment_request_id = db.Column(db.Integer, db.ForeignKey('payment_request.id'), nullable=False, index=True)
    event_id = db.Column(db.Integer, nullable=False, unique=True)
    recipient = db.Column(db.String(254), nullable=False)
    receipt_token = db.Column(db.String(100), nullable=False, unique=True)
    payload = db.Column(db.Text, nullable=False)
    status = db.Column(db.String(24), nullable=False, default='pending', index=True)
    gmail_message_id = db.Column(db.String(200), nullable=True)
    last_error = db.Column(db.String(250), nullable=True)
    sent_at = db.Column(db.DateTime(timezone=True), nullable=True)
    payment = db.relationship('PaymentRequest', backref=db.backref('payee_notifications', cascade='all, delete-orphan'))


class ClientInvoiceNotification(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    billing_request_id = db.Column(db.Integer, db.ForeignKey('billing_request.id'), nullable=False, index=True)
    event_id = db.Column(db.Integer, nullable=False, unique=True)
    recipient = db.Column(db.String(254), nullable=False)
    receipt_token = db.Column(db.String(100), nullable=False, unique=True)
    payload = db.Column(db.Text, nullable=False)
    status = db.Column(db.String(24), nullable=False, default='pending', index=True)
    gmail_message_id = db.Column(db.String(200), nullable=True)
    last_error = db.Column(db.String(250), nullable=True)
    sent_at = db.Column(db.DateTime(timezone=True), nullable=True)
    billing = db.relationship('BillingRequest', backref=db.backref('client_notifications', cascade='all, delete-orphan'))


class PaymentReviewNotification(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    payment_request_id = db.Column(db.Integer, db.ForeignKey("payment_request.id"), nullable=False, index=True)
    review_event_id = db.Column(db.Integer, nullable=False, unique=True)
    recipient = db.Column(db.String(254), nullable=False)
    status = db.Column(db.String(24), nullable=False, default="pending", index=True)
    gmail_message_id = db.Column(db.String(200), nullable=True)
    last_error = db.Column(db.String(250), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    sent_at = db.Column(db.DateTime(timezone=True), nullable=True)
    payment = db.relationship("PaymentRequest", backref=db.backref("review_notifications", cascade="all, delete-orphan"))


class PaymentRequestEvent(db.Model):
    __tablename__ = "payment_request_event"

    id = db.Column(db.Integer, primary_key=True)
    payment_request_id = db.Column(
        db.Integer,
        db.ForeignKey("payment_request.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    event_type = db.Column(db.String(120), nullable=False, index=True)
    previous_status = db.Column(db.String(40), nullable=True)
    new_status = db.Column(db.String(40), nullable=True)
    comment = db.Column(db.Text, nullable=True)
    created_by_user_id = db.Column(db.Integer, db.ForeignKey("app_user.id"), nullable=True, index=True)
    created_by_department = db.Column(db.String(40), nullable=True)
    created_on = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), index=True)

    payment_request = db.relationship(
        "PaymentRequest",
        backref=db.backref("events", lazy=True, cascade="all, delete-orphan", order_by="desc(PaymentRequestEvent.created_on)"),
    )
    created_by = db.relationship("User")


class BillingRequest(db.Model):
    __tablename__ = "billing_request"
    __table_args__ = (
        db.UniqueConstraint("request_number", name="uq_billing_request_number"),
    )

    id = db.Column(db.Integer, primary_key=True)
    request_number = db.Column(db.String(40), nullable=False, unique=True, index=True)
    requester_user_id = db.Column(db.Integer, db.ForeignKey("app_user.id"), nullable=True, index=True)
    requester_department = db.Column(db.String(40), nullable=True, index=True)
    automatic_payment_notification = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    payment_notification_email = db.Column(db.String(254), nullable=True)
    payment_notification_language = db.Column(db.String(2), nullable=False, default='en', server_default='en')
    client_contact_id = db.Column(db.Integer, db.ForeignKey("finance_client_contact.id"), nullable=True, index=True)
    client_name_snapshot = db.Column(db.String(180), nullable=True)
    concept_id = db.Column(db.Integer, db.ForeignKey("finance_concept.id"), nullable=False, index=True)
    concept_name_snapshot = db.Column(db.String(120), nullable=False)
    description = db.Column(db.Text, nullable=False)
    currency = db.Column(db.String(10), nullable=False, index=True)
    amount = db.Column(db.Numeric(14, 2), nullable=False)
    client_tax_id = db.Column(db.String(80), nullable=True)
    vat_status_invoice_type = db.Column(db.String(80), nullable=True)
    client_full_address = db.Column(db.String(500), nullable=True)
    requested_invoice_issue_date = db.Column(db.Date, nullable=True, index=True)
    scheduled_invoice_issue_date = db.Column(db.Date, nullable=True, index=True)
    invoice_number = db.Column(db.String(120), nullable=True)
    invoice_link = db.Column(db.String(500), nullable=True)
    supporting_documentation_url = db.Column(db.String(500), nullable=True)
    requester_comments = db.Column(db.Text, nullable=True)
    finance_comments = db.Column(db.Text, nullable=True)
    status = db.Column(db.String(40), nullable=False, default="Requested", index=True)
    visibility_mode = db.Column(db.String(40), nullable=False, default="Standard", index=True)
    is_archived = db.Column(db.Boolean, nullable=False, default=False, index=True)
    archived_at = db.Column(db.DateTime(timezone=True), nullable=True)
    archived_by_user_id = db.Column(db.Integer, db.ForeignKey("app_user.id"), nullable=True)
    archived_by_department = db.Column(db.String(40), nullable=True)
    created_on = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), index=True)
    updated_on = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    requester = db.relationship("User", foreign_keys=[requester_user_id])
    client_contact = db.relationship("FinanceClientContact")
    concept = db.relationship("FinanceConcept")


class BillingRequestEvent(db.Model):
    __tablename__ = "billing_request_event"

    id = db.Column(db.Integer, primary_key=True)
    billing_request_id = db.Column(
        db.Integer,
        db.ForeignKey("billing_request.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    event_type = db.Column(db.String(120), nullable=False, index=True)
    previous_status = db.Column(db.String(40), nullable=True)
    new_status = db.Column(db.String(40), nullable=True)
    comment = db.Column(db.Text, nullable=True)
    created_by_user_id = db.Column(db.Integer, db.ForeignKey("app_user.id"), nullable=True, index=True)
    created_by_department = db.Column(db.String(40), nullable=True)
    created_on = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), index=True)

    billing_request = db.relationship(
        "BillingRequest",
        backref=db.backref("events", lazy=True, cascade="all, delete-orphan", order_by="desc(BillingRequestEvent.created_on)"),
    )
    created_by = db.relationship("User")


class QualityProcessTiming(db.Model):
    """Observed process transitions; never infer historical enablement dates."""
    __table_args__ = (db.UniqueConstraint('exam_session_id', 'process_key', name='uq_quality_process_timing'),)
    id = db.Column(db.Integer, primary_key=True)
    exam_session_id = db.Column(db.Integer, db.ForeignKey('exam_session.id', ondelete='CASCADE'), nullable=False, index=True)
    process_key = db.Column(db.String(30), nullable=False)
    state = db.Column(db.String(30), nullable=False)
    enabled = db.Column(db.Boolean, nullable=False, default=False)
    observed_at = db.Column(db.DateTime(timezone=True), nullable=False)
    enabled_at = db.Column(db.DateTime(timezone=True))
    first_action_at = db.Column(db.DateTime(timezone=True))
    completed_at = db.Column(db.DateTime(timezone=True))
    reopenings = db.Column(db.Integer, nullable=False, default=0)
    history_json = db.Column(db.Text, nullable=False, default='[]')
    exam_session = db.relationship('ExamSession', backref=db.backref('quality_timings', cascade='all, delete-orphan'))


class ProcessClock(db.Model):
    """One clock per session process, shared schedule or shipment bundle."""
    id = db.Column(db.Integer, primary_key=True)
    owner_key = db.Column(db.String(100), nullable=False, unique=True, index=True)
    block = db.Column(db.String(30), nullable=False, index=True)
    category = db.Column(db.String(30), nullable=False, default='Blocked', index=True)
    has_begun = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    started_at = db.Column(db.DateTime(timezone=True), index=True)
    completed_at = db.Column(db.DateTime(timezone=True), index=True)
    tracked_from = db.Column(db.DateTime(timezone=True), nullable=False)
    coverage_complete = db.Column(db.Boolean, nullable=False, default=False)
    path_seconds = db.Column(db.Float, nullable=False, default=0)
    external_seconds = db.Column(db.Float, nullable=False, default=0)
    incident_seconds = db.Column(db.Float, nullable=False, default=0)
    manual_reason = db.Column(db.String(40))
    manual_note = db.Column(db.Text)
    manual_by = db.Column(db.String(160))
    revision = db.Column(db.Integer, nullable=False, default=0)
    reopenings = db.Column(db.Integer, nullable=False, default=0)
    next_check_at = db.Column(db.DateTime(timezone=True), index=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))


class ProcessClockSession(db.Model):
    __table_args__ = (
        db.UniqueConstraint('clock_id', 'exam_session_id', name='uq_process_clock_session'),
        db.Index('ix_process_clock_session_current', 'exam_session_id', 'block', 'is_current'),
    )
    id = db.Column(db.Integer, primary_key=True)
    clock_id = db.Column(db.Integer, db.ForeignKey('process_clock.id'), nullable=False, index=True)
    exam_session_id = db.Column(db.Integer, db.ForeignKey('exam_session.id', ondelete='CASCADE'), nullable=False, index=True)
    block = db.Column(db.String(30), nullable=False)
    is_current = db.Column(db.Boolean, nullable=False, default=True)
    clock = db.relationship('ProcessClock', backref=db.backref('session_links', lazy=True))
    exam_session = db.relationship('ExamSession', backref=db.backref('process_clock_links', cascade='all, delete-orphan'))


class ProcessInterval(db.Model):
    __table_args__ = (db.Index('uq_process_interval_open', 'clock_id', unique=True, sqlite_where=text('ended_at IS NULL'), postgresql_where=text('ended_at IS NULL')),
                      db.Index('ix_process_interval_history', 'clock_id', 'started_at', 'id'),
                      db.Index('ix_process_interval_category_dates', 'category', 'started_at', 'ended_at'),)
    id = db.Column(db.Integer, primary_key=True)
    clock_id = db.Column(db.Integer, db.ForeignKey('process_clock.id'), nullable=False, index=True)
    category = db.Column(db.String(30), nullable=False, index=True)
    started_at = db.Column(db.DateTime(timezone=True), nullable=False)
    ended_at = db.Column(db.DateTime(timezone=True), index=True)
    reason = db.Column(db.String(60), nullable=False, default='')
    note = db.Column(db.Text, nullable=False, default='')
    incident_ids_json = db.Column(db.Text, nullable=False, default='[]')
    source = db.Column(db.String(40), nullable=False, default='operational')
    created_by = db.Column(db.String(160), nullable=False, default='System')
    clock = db.relationship('ProcessClock', backref=db.backref('intervals', lazy=True))


class ProcessClockIncident(db.Model):
    __table_args__ = (db.UniqueConstraint('clock_id', 'incident_id', name='uq_process_clock_incident'),)
    id = db.Column(db.Integer, primary_key=True)
    clock_id = db.Column(db.Integer, db.ForeignKey('process_clock.id'), nullable=False, index=True)
    incident_id = db.Column(db.Integer, db.ForeignKey('exam_session_incident.id', ondelete='CASCADE'), nullable=False, index=True)
    clock = db.relationship('ProcessClock')
    incident = db.relationship('ExamSessionIncident')


class PostAttendance(db.Model):
    exam_session_id = db.Column(db.Integer, db.ForeignKey('exam_session.id'), primary_key=True)
    submission_status = db.Column(db.String(30), nullable=False, default='')
    verified = db.Column(db.Boolean, nullable=False, default=False)
    review_results_notified = db.Column(db.Boolean, nullable=False, default=False)
    internal_activity = db.Column(db.Boolean, nullable=False, default=False)
    internal_started_at = db.Column(db.DateTime(timezone=True))
    records_completed_at = db.Column(db.DateTime(timezone=True))
    notifications_completed_at = db.Column(db.DateTime(timezone=True))
    review_completed_at = db.Column(db.DateTime(timezone=True))
    rescheduling_completed_at = db.Column(db.DateTime(timezone=True))
    no_documentation_received = db.Column(db.Boolean, nullable=False, default=False)
    revision = db.Column(db.Integer, nullable=False, default=0)
    updated_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))


class AttendanceInstitution(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    exam_session_id = db.Column(db.Integer, db.ForeignKey('exam_session.id'), nullable=False, index=True)
    name = db.Column(db.String(250), nullable=False)
    is_main = db.Column(db.Boolean, nullable=False, default=False)
    notifications = db.Column(db.Text, nullable=False, default='{}')
    __table_args__ = (db.Index('uq_attendance_main_institution','exam_session_id',unique=True,
                              sqlite_where=db.text('is_main = 1'),postgresql_where=db.text('is_main = TRUE')),)


class AttendanceDocument(db.Model):
    file_id = db.Column(db.String(160), primary_key=True)
    folder_id = db.Column(db.String(160), nullable=False)
    filename = db.Column(db.String(500), nullable=False)
    mime_type = db.Column(db.String(160), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))


class AttendanceModule(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    institution_id = db.Column(db.Integer, db.ForeignKey('attendance_institution.id'), nullable=False, index=True)
    module = db.Column(db.String(60), nullable=False)
    document_id = db.Column(db.String(160), db.ForeignKey('attendance_document.file_id'), nullable=True)
    document = db.relationship('AttendanceDocument')
    __table_args__ = (db.UniqueConstraint('institution_id','module',name='uq_attendance_institution_module'),)


class AbsenceCandidate(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    exam_session_id = db.Column(db.Integer, db.ForeignKey('exam_session.id'), nullable=False, index=True)
    institution_id = db.Column(db.Integer, db.ForeignKey('attendance_institution.id'), nullable=False, index=True)
    number = db.Column(db.String(80), nullable=False)
    number_key = db.Column(db.String(80), nullable=False)
    name = db.Column(db.String(250), nullable=False)
    document_id = db.Column(db.String(160), db.ForeignKey('attendance_document.file_id'), nullable=True)
    component_reason = db.Column(db.Text, nullable=False, default='', server_default='')
    it_reason = db.Column(db.Text, nullable=False, default='', server_default='')
    exam = db.Column(db.String(100), nullable=False, default='')
    absent_modules = db.Column(db.Text, nullable=False, default='[]')
    approved = db.Column(db.Boolean, nullable=False, default=False)
    institution_name = db.Column(db.String(250), nullable=False, default='')
    review_status = db.Column(db.String(20), nullable=False, default='Pending')
    decline_reason = db.Column(db.Text, nullable=False, default='')
    requested_rescheduled_for = db.Column(db.String(80), nullable=False, default='')
    notes = db.Column(db.Text, nullable=False, default='')
    rescheduling_considerations = db.Column(db.Text, nullable=False, default='', server_default='')
    sinapsis_updated_at = db.Column(db.DateTime(timezone=True))
    sinapsis_updated_by = db.Column(db.String(250), nullable=False, default='', server_default='')
    sinapsis_fingerprint = db.Column(db.String(64), nullable=False, default='', server_default='')
    rescheduled_for = db.Column(db.String(80), nullable=False, default='')
    currency = db.Column(db.String(3), nullable=False, default='')
    credit_balance = db.Column(db.Numeric(18,2), nullable=True)
    document = db.relationship('AttendanceDocument')
    __table_args__ = (db.UniqueConstraint('exam_session_id','number_key',name='uq_absence_candidate_session_number'),)


class AbsenceSubmissionEvent(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    candidate_id = db.Column(db.Integer, db.ForeignKey('absence_candidate.id'), nullable=False, index=True)
    file_id = db.Column(db.String(160), nullable=False)
    action = db.Column(db.String(20), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))


class AttendanceEvent(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    exam_session_id = db.Column(db.Integer, db.ForeignKey('exam_session.id'), nullable=False, index=True)
    source = db.Column(db.String(20), nullable=False)
    action = db.Column(db.String(60), nullable=False)
    payload = db.Column(db.Text, nullable=False, default='{}')
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))


class ExamRecordsControl(db.Model):
    exam_session_id = db.Column(db.Integer, db.ForeignKey("exam_session.id"), primary_key=True)
    started = db.Column(db.Boolean, nullable=False, default=False)
    final_status = db.Column(db.String(30), nullable=False, default="Not started")
    checked_revision = db.Column(db.Text, nullable=True)
    incidents = db.Column(db.Text, nullable=False, default="[]")
    updated_by = db.Column(db.String(160), nullable=True)


class ExaminerSpeakingRecord(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    exam_session_id = db.Column(db.Integer, db.ForeignKey("exam_session.id"), nullable=False, index=True)
    person_ref = db.Column(db.String(60), nullable=False)
    file_id = db.Column(db.String(160), nullable=False)
    folder_id = db.Column(db.String(160), nullable=False)
    filename = db.Column(db.String(500), nullable=False)
    mime_type = db.Column(db.String(160), nullable=False)
    updated_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))
    __table_args__ = (db.UniqueConstraint("exam_session_id", "person_ref"),)


class BeyondSetupControl(db.Model):
    exam_session_id = db.Column(db.Integer, db.ForeignKey("exam_session.id"), primary_key=True)
    completed_steps = db.Column(db.Integer, nullable=False, default=0)
    revision = db.Column(db.String(64), nullable=False)
    updated_by = db.Column(db.String(160), nullable=True)


class RWMarkingRecord(db.Model):
    exam_session_id = db.Column(db.Integer, db.ForeignKey("exam_session.id"), primary_key=True)
    file_id = db.Column(db.String(160), nullable=False)
    folder_id = db.Column(db.String(160), nullable=False)
    filename = db.Column(db.String(500), nullable=False)
    mime_type = db.Column(db.String(160), nullable=False)
    updated_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))


class SpeakingRecordsSetup(db.Model):
    exam_session_id = db.Column(db.Integer, db.ForeignKey("exam_session.id"), primary_key=True)
    completed_steps = db.Column(db.Integer, nullable=False, default=0)
    revision = db.Column(db.String(64), nullable=False)
    updated_by = db.Column(db.String(160), nullable=True)


class ListeningRecordsSetup(db.Model):
    exam_session_id = db.Column(db.Integer, db.ForeignKey("exam_session.id"), primary_key=True)
    completed_steps = db.Column(db.Integer, nullable=False, default=0)
    revision = db.Column(db.String(64), nullable=False)
    updated_by = db.Column(db.String(160), nullable=True)


class ListeningMarkingRecord(db.Model):
    exam_session_id = db.Column(db.Integer, db.ForeignKey("exam_session.id"), primary_key=True)
    file_id = db.Column(db.String(160), nullable=False)
    folder_id = db.Column(db.String(160), nullable=False)
    filename = db.Column(db.String(500), nullable=False)
    mime_type = db.Column(db.String(160), nullable=False)
    updated_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))


class ExamSessionPenCandidate(db.Model):
    id = db.Column(db.String(36), primary_key=True)
    exam_session_id = db.Column(db.Integer, db.ForeignKey('exam_session.id'), nullable=False, index=True)
    candidate_no = db.Column(db.String(80), nullable=False)
    candidate_name = db.Column(db.String(300), nullable=False)
    examiner_refs = db.Column(db.Text, nullable=False, default='[]')
    recommendations_html = db.Column(db.Text, nullable=False, default='')
    file_id = db.Column(db.String(160), nullable=True)
    filename = db.Column(db.String(500), nullable=True)
    mime_type = db.Column(db.String(160), nullable=True)
    revision = db.Column(db.Integer, nullable=False, default=1)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))
    exam_session = db.relationship('ExamSession', backref=db.backref('pen_candidates', cascade='all, delete-orphan'))
    __mapper_args__ = {'version_id_col': revision}


class ExamSessionPenControl(db.Model):
    no_arrangements_required = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    exam_session_id = db.Column(db.Integer, db.ForeignKey('exam_session.id'), primary_key=True)
    confirmed_snapshot = db.Column(db.String(64), nullable=False, default='')
    confirmed_at = db.Column(db.DateTime(timezone=True), nullable=True)
    confirmed_by = db.Column(db.String(254), nullable=False, default='')
    exam_session = db.relationship('ExamSession', backref=db.backref('pen_control', uselist=False, cascade='all, delete-orphan'))


class ExamSessionAnnouncementControl(db.Model):
    exam_session_id = db.Column(db.Integer, db.ForeignKey('exam_session.id'), primary_key=True)
    enabled = db.Column(db.Boolean, nullable=False, default=False)
    ready = db.Column(db.Boolean, nullable=False, default=False)
    revision = db.Column(db.Integer, nullable=False, default=1)
    exam_session = db.relationship('ExamSession', backref=db.backref('announcement_control', uselist=False, cascade='all, delete-orphan'))
    __mapper_args__ = {'version_id_col': revision}


class ExamSessionAnnouncement(db.Model):
    id = db.Column(db.String(36), primary_key=True)
    exam_session_id = db.Column(db.Integer, db.ForeignKey('exam_session.id'), nullable=False, index=True)
    title = db.Column(db.String(300), nullable=False)
    file_id = db.Column(db.String(160), nullable=False)
    filename = db.Column(db.String(500), nullable=False)
    mime_type = db.Column(db.String(160), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    exam_session = db.relationship('ExamSession', backref=db.backref('announcements', cascade='all, delete-orphan'))


class StaffSharedSessionReportDraft(db.Model):
    exam_session_id = db.Column(db.Integer, db.ForeignKey('exam_session.id'), primary_key=True)
    values_json = db.Column(db.Text, nullable=False, default='{}')
    revision = db.Column(db.Integer, nullable=False, default=1)
    exam_session = db.relationship('ExamSession', backref=db.backref('shared_report_draft', uselist=False, cascade='all, delete-orphan'))
    __mapper_args__ = {'version_id_col': revision}


class ReturnSubmittedExam(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    exam_session_id = db.Column(db.Integer, db.ForeignKey('exam_session.id'), nullable=False, index=True)
    module = db.Column(db.String(60), nullable=False)
    document_id = db.Column(db.String(160), db.ForeignKey('attendance_document.file_id'), nullable=True)
    document = db.relationship('AttendanceDocument')
    candidates = db.Column(db.Integer, nullable=True)
    updated_at = db.Column(db.DateTime(timezone=True), nullable=True)
    updated_by = db.Column(db.String(120), nullable=True)
    __table_args__ = (db.UniqueConstraint('exam_session_id','module',name='uq_return_submitted_exam_module'),
                      db.CheckConstraint('candidates IS NULL OR candidates >= 1', name='ck_return_submitted_candidates_positive'))


class ReturnPackageReview(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    exam_session_id = db.Column(db.Integer, db.ForeignKey('exam_session.id'), nullable=False, index=True)
    module_group = db.Column(db.String(10), nullable=False)
    status = db.Column(db.String(30), nullable=False, default='Pending')
    source_signature = db.Column(db.String(64), nullable=False, default='')
    reset_required = db.Column(db.Boolean, nullable=False, default=False)
    reset_reason = db.Column(db.Text, nullable=False, default='')
    revision = db.Column(db.Integer, nullable=False, default=1)
    __table_args__ = (db.UniqueConstraint('exam_session_id','module_group',name='uq_return_package_review_module'),)
    __mapper_args__ = {'version_id_col': revision}


class ReturnPackageDiscrepancy(db.Model):
    step_no = db.Column(db.Integer, nullable=False, default=1, server_default='1')
    id = db.Column(db.String(36), primary_key=True)
    review_id = db.Column(db.Integer, db.ForeignKey('return_package_review.id'), nullable=False, index=True)
    description = db.Column(db.Text, nullable=False)
    sinapsis_changes = db.Column(db.String(30), nullable=False)
    staff_json = db.Column(db.Text, nullable=False, default='[]')
    notes = db.Column(db.Text, nullable=False, default='')
    status = db.Column(db.String(30), nullable=False, default='In process')
    deleted = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))


class ReturnPackageReviewEvent(db.Model):
    step_no = db.Column(db.Integer, nullable=False, default=1, server_default='1')
    id = db.Column(db.Integer, primary_key=True)
    review_id = db.Column(db.Integer, db.ForeignKey('return_package_review.id'), nullable=False, index=True)
    note = db.Column(db.Text, nullable=False)
    payload = db.Column(db.Text, nullable=False, default='{}')
    created_by = db.Column(db.String(120), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))


class ReturnPackageReviewPoint(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    review_id = db.Column(db.Integer, db.ForeignKey('return_package_review.id'), nullable=False, index=True)
    step_no = db.Column(db.Integer, nullable=False)
    status = db.Column(db.String(30), nullable=False, default='Pending')
    source_signature = db.Column(db.String(64), nullable=False, default='')
    reset_required = db.Column(db.Boolean, nullable=False, default=False)
    reset_reason = db.Column(db.Text, nullable=False, default='')
    __table_args__ = (db.UniqueConstraint('review_id','step_no',name='uq_return_package_review_point'),)


class DigitalisationYearCounter(db.Model):
    year = db.Column(db.Integer, primary_key=True)
    last_number = db.Column(db.Integer, nullable=False, default=0)


class DigitalisationBundle(db.Model):
    exam_set_number = db.Column(db.String(80), nullable=False, default='', server_default='')
    marking_criteria_l = db.Column(db.Text, nullable=False, default='', server_default='')
    marking_criteria_rw = db.Column(db.Text, nullable=False, default='', server_default='')
    pen_marking_criteria_l = db.Column(db.Text, nullable=False, default='', server_default='')
    pen_marking_criteria_rw = db.Column(db.Text, nullable=False, default='', server_default='')
    shipment_address = db.Column(db.Text, nullable=False, default='', server_default='')
    shipped_at = db.Column(db.DateTime(timezone=True), nullable=True)
    shipped_by = db.Column(db.String(120), nullable=True)
    id = db.Column(db.Integer, primary_key=True)
    year = db.Column(db.Integer, nullable=False, index=True)
    number = db.Column(db.Integer, nullable=False)
    shipment_date = db.Column(db.Date, nullable=False)
    deleted = db.Column(db.Boolean, nullable=False, default=False)
    revision = db.Column(db.Integer, nullable=False, default=1)
    created_by = db.Column(db.String(120), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    __table_args__ = (db.UniqueConstraint('year','number',name='uq_digitalisation_bundle_number'),)
    __mapper_args__ = {'version_id_col': revision}


class DigitalisationBundleSession(db.Model):
    exam_session_id = db.Column(db.Integer, db.ForeignKey('exam_session.id',ondelete='CASCADE'), primary_key=True)
    bundle_id = db.Column(db.Integer, db.ForeignKey('digitalisation_bundle.id'), nullable=False, index=True)


class DigitalisationBundleEvent(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    bundle_id = db.Column(db.Integer, db.ForeignKey('digitalisation_bundle.id'), nullable=False, index=True)
    action = db.Column(db.String(40), nullable=False)
    payload = db.Column(db.Text, nullable=False, default='{}')
    created_by = db.Column(db.String(120), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))


class DigitalisationAddition(db.Model):
    exam_session_id = db.Column(db.Integer, db.ForeignKey('exam_session.id'), primary_key=True)
    module_group = db.Column(db.String(10), primary_key=True)
    bundle_id = db.Column(db.Integer, db.ForeignKey('digitalisation_bundle.id'), nullable=False)
    signature = db.Column(db.String(64), nullable=False)
    added_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    added_by = db.Column(db.String(120), nullable=True)


class DigitalisationProcessShare(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    token = db.Column(db.String(100), nullable=False, unique=True)
    enabled = db.Column(db.Boolean, nullable=False, default=True)


class DigitalisationProcessRow(db.Model):
    extra_help = db.Column(db.Text, nullable=False, default='[]', server_default='[]')
    marking_status = db.Column(db.String(30), nullable=False, default='Pending', server_default='Pending')
    id = db.Column(db.String(36), primary_key=True)
    bundle_id = db.Column(db.Integer, db.ForeignKey('digitalisation_bundle.id'), nullable=False, index=True)
    exam_session_id = db.Column(db.Integer, db.ForeignKey('exam_session.id'), nullable=False)
    module_group = db.Column(db.String(10), nullable=False)
    snapshot = db.Column(db.Text, nullable=False)
    status = db.Column(db.String(30), nullable=False, default='Pending')
    external_open = db.Column(db.Boolean, nullable=False, default=True)
    revision = db.Column(db.Integer, nullable=False, default=1)
    __table_args__ = (db.UniqueConstraint('bundle_id','exam_session_id','module_group',name='uq_digitalisation_process_row'),)
    __mapper_args__ = {'version_id_col': revision}


class DigitalisationProcessFile(db.Model):
    verified = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    id = db.Column(db.String(36), primary_key=True)
    row_id = db.Column(db.String(36), db.ForeignKey('digitalisation_process_row.id'), nullable=False, index=True)
    kind = db.Column(db.String(20), nullable=False)
    document_id = db.Column(db.String(160), db.ForeignKey('attendance_document.file_id'), nullable=False)
    document = db.relationship('AttendanceDocument')


class DigitalisationProcessEvent(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    row_id = db.Column(db.String(36), db.ForeignKey('digitalisation_process_row.id'), nullable=False, index=True)
    action = db.Column(db.String(40), nullable=False)
    payload = db.Column(db.Text, nullable=False, default='{}')
    actor = db.Column(db.String(120), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))


class ReturnPackageFile(db.Model):
    id = db.Column(db.String(36), primary_key=True)
    exam_session_id = db.Column(db.Integer, db.ForeignKey('exam_session.id'), nullable=False, index=True)
    module_group = db.Column(db.String(10), nullable=False)
    number = db.Column(db.Integer, nullable=False)
    document_id = db.Column(db.String(160), db.ForeignKey('attendance_document.file_id'), nullable=False)
    document = db.relationship('AttendanceDocument')
    deleted = db.Column(db.Boolean, nullable=False, default=False)
    __table_args__ = (db.UniqueConstraint('exam_session_id','module_group','number',name='uq_return_package_file_number'),)


class StaffReimbursement(db.Model):
    id = db.Column(db.String(36), primary_key=True)
    person_ref = db.Column(db.String(80), nullable=False, index=True)
    staff_name = db.Column(db.String(300), nullable=False)
    exam_session_id = db.Column(db.Integer, db.ForeignKey('exam_session.id'), nullable=False, index=True)
    card_id = db.Column(db.Integer, db.ForeignKey('staff_logistics_card.id'), nullable=False)
    role = db.Column(db.String(200), nullable=False)
    year = db.Column(db.Integer, nullable=False, index=True)
    amount = db.Column(db.Numeric(16,2), nullable=False)
    currency = db.Column(db.String(3), nullable=False)
    concept = db.Column(db.String(300), nullable=False)
    description = db.Column(db.String(1000), nullable=False, default='')
    status = db.Column(db.String(20), nullable=False, default='Pending', index=True)
    rejection_reason = db.Column(db.Text, nullable=False, default='')
    submitted_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    paid_at = db.Column(db.DateTime(timezone=True))
    deleted = db.Column(db.Boolean, nullable=False, default=False)
    revision = db.Column(db.Integer, nullable=False, default=1)
    exam_session = db.relationship('ExamSession')
    __mapper_args__ = {'version_id_col': revision}
    __table_args__ = (db.CheckConstraint('amount > 0',name='ck_reimbursement_positive'),)


class StaffReimbursementReceipt(db.Model):
    original_name = db.Column(db.String(500),nullable=False,default='')
    id = db.Column(db.String(36), primary_key=True)
    reimbursement_id = db.Column(db.String(36),db.ForeignKey('staff_reimbursement.id'),nullable=False,index=True)
    document_id = db.Column(db.String(160),db.ForeignKey('attendance_document.file_id'),nullable=False)
    document = db.relationship('AttendanceDocument')
    removed = db.Column(db.Boolean,nullable=False,default=False)


class StaffReimbursementPayment(db.Model):
    __table_args__ = (db.Index('uq_pending_reimbursement_payment','person_ref','year','currency',unique=True,sqlite_where=db.text('active = 1 AND completed_at IS NULL'),postgresql_where=db.text('active = true AND completed_at IS NULL')),)
    id = db.Column(db.String(36),primary_key=True)
    staff_name = db.Column(db.String(300),nullable=False,default='')
    account_id = db.Column(db.String(120),nullable=False,default='')
    person_ref = db.Column(db.String(80),nullable=False,index=True)
    year = db.Column(db.Integer,nullable=False,index=True)
    currency = db.Column(db.String(3),nullable=False)
    active = db.Column(db.Boolean,nullable=False,default=True)
    completed_at = db.Column(db.DateTime(timezone=True))
    completed_by = db.Column(db.String(200))
    revision = db.Column(db.Integer,nullable=False,default=1)
    __mapper_args__ = {'version_id_col': revision}


class StaffReimbursementPaymentItem(db.Model):
    __table_args__ = (db.Index('uq_active_reimbursement_allocation','reimbursement_id',unique=True,sqlite_where=db.text('active = 1'),postgresql_where=db.text('active = true')),)
    id = db.Column(db.Integer,primary_key=True)
    payment_id = db.Column(db.String(36),db.ForeignKey('staff_reimbursement_payment.id'),nullable=False,index=True)
    reimbursement_id = db.Column(db.String(36),db.ForeignKey('staff_reimbursement.id'),nullable=False,index=True)
    active = db.Column(db.Boolean,nullable=False,default=True)
    amount = db.Column(db.Numeric(16,2),nullable=False)
    concept = db.Column(db.String(300),nullable=False)
    session_name = db.Column(db.String(500),nullable=False)
    reimbursement = db.relationship('StaffReimbursement')


class StaffReimbursementEvent(db.Model):
    id = db.Column(db.Integer,primary_key=True)
    person_ref = db.Column(db.String(80),nullable=False,index=True)
    reimbursement_id = db.Column(db.String(36),db.ForeignKey('staff_reimbursement.id'))
    action = db.Column(db.String(30),nullable=False)
    request_key = db.Column(db.String(100),nullable=False,unique=True)
    payload = db.Column(db.Text,nullable=False)
    actor = db.Column(db.String(200),nullable=False)
    created_at = db.Column(db.DateTime(timezone=True),nullable=False,default=lambda: datetime.now(timezone.utc))


class SessionAnnouncementPlayback(db.Model):
    exam_session_id = db.Column(db.Integer, db.ForeignKey('exam_session.id', ondelete='CASCADE'), primary_key=True)
    data = db.Column(db.Text, nullable=False, default='{}', server_default='{}')
    revision = db.Column(db.Integer, nullable=False, default=1)
    exam_session = db.relationship('ExamSession', backref=db.backref('announcement_playback', uselist=False, cascade='all, delete-orphan'))
    __mapper_args__ = {'version_id_col': revision}


class SessionFormAccess(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    exam_session_id = db.Column(db.Integer, db.ForeignKey('exam_session.id'), nullable=False, index=True)
    kind = db.Column(db.String(20), nullable=False)
    institution_id = db.Column(db.Integer, nullable=False, default=0)
    is_open = db.Column(db.Boolean, nullable=False, default=False)
    revision = db.Column(db.Integer, nullable=False, default=0)
    exam_session = db.relationship('ExamSession', backref=db.backref('form_access', cascade='all, delete-orphan'))
    __table_args__ = (db.UniqueConstraint('exam_session_id', 'kind', 'institution_id', name='uq_session_form_access'),)


class SessionFormEvent(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    exam_session_id = db.Column(db.Integer, db.ForeignKey('exam_session.id'), nullable=False, index=True)
    kind = db.Column(db.String(20), nullable=False)
    institution_id = db.Column(db.Integer, nullable=False, default=0)
    action = db.Column(db.String(30), nullable=False)
    actor = db.Column(db.String(250), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    payload = db.Column(db.Text, nullable=False, default='{}')
    exam_session = db.relationship('ExamSession', backref=db.backref('form_events', cascade='all, delete-orphan'))


class StaffFeedbackCompletion(db.Model):
    """Annual completion receipt; anonymous responses have no link to this row."""
    __table_args__ = (db.UniqueConstraint('person_ref', 'year', name='uq_staff_feedback_completion'),)
    id = db.Column(db.Integer, primary_key=True)
    person_ref = db.Column(db.String(80), nullable=False, index=True)
    year = db.Column(db.Integer, nullable=False, index=True)
    completed = db.Column(db.Boolean, nullable=False, default=False)
    last_anonymous = db.Column(db.Boolean, nullable=False, default=True)
    revision = db.Column(db.Integer, nullable=False, default=0)


class StaffFeedbackResponse(db.Model):
    """Anonymous responses contain no staff, share, receipt or submission-time identifier."""
    id = db.Column(db.String(40), primary_key=True)
    year = db.Column(db.Integer, nullable=False, index=True)
    person_ref = db.Column(db.String(80), nullable=True, index=True)
    profile_name = db.Column(db.String(160), nullable=True)
    entered_name = db.Column(db.String(160), nullable=False, default='')
    submitted_on = db.Column(db.Date, nullable=False)
    answers_json = db.Column(db.Text, nullable=False)
    questionnaire_json = db.Column(db.Text, nullable=False)


class StaffFeedbackReopenEvent(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    person_ref = db.Column(db.String(80), nullable=False, index=True)
    year = db.Column(db.Integer, nullable=False)
    actor = db.Column(db.String(160), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))


class StaffSubmissionDeadlineException(db.Model):
    __table_args__ = (db.UniqueConstraint('person_ref', 'year', name='uq_staff_submission_deadline_exception'),)
    id = db.Column(db.Integer, primary_key=True)
    person_ref = db.Column(db.String(80), nullable=False, index=True)
    year = db.Column(db.Integer, nullable=False, index=True)
    enabled = db.Column(db.Boolean, nullable=False, default=False)
    revision = db.Column(db.Integer, nullable=False, default=0)
    updated_by = db.Column(db.String(160), nullable=True)
    updated_at = db.Column(db.DateTime(timezone=True), nullable=True)


class StaffSubmissionDeadlineExceptionEvent(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    person_ref = db.Column(db.String(80), nullable=False, index=True)
    year = db.Column(db.Integer, nullable=False)
    enabled = db.Column(db.Boolean, nullable=False)
    actor = db.Column(db.String(160), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))


class OnlineResultsMarking(db.Model):
    """One marking confirmation for every module in an online session."""
    exam_session_id = db.Column(db.Integer, db.ForeignKey('exam_session.id', ondelete='CASCADE'), primary_key=True)
    status = db.Column(db.String(30), nullable=False, default='Pending')
    revision = db.Column(db.Integer, nullable=False, default=1)
    __mapper_args__ = {'version_id_col': revision}


class OnlineResultsMarkingEvent(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    exam_session_id = db.Column(db.Integer, db.ForeignKey('exam_session.id', ondelete='CASCADE'), nullable=False, index=True)
    at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    actor = db.Column(db.String(250), nullable=False)
    action = db.Column(db.String(80), nullable=False)
    detail = db.Column(db.Text, nullable=False, default='')


class ResultsCommunication(db.Model):
    """One shared, versioned workflow for a concatenated session component."""
    id = db.Column(db.Integer, primary_key=True)
    group_key = db.Column(db.String(1000), nullable=False, unique=True)
    member_ids = db.Column(db.Text, nullable=False)
    signature = db.Column(db.Text, nullable=False)
    moderated_at = db.Column(db.DateTime(timezone=True))
    moderated_by = db.Column(db.String(250))
    released_at = db.Column(db.DateTime(timezone=True))
    released_by = db.Column(db.String(250))
    completed_at = db.Column(db.DateTime(timezone=True))
    completed_by = db.Column(db.String(250))
    sent = db.Column(db.Text, nullable=False, default='{}')
    revision = db.Column(db.Integer, nullable=False, default=1)
    __mapper_args__ = {'version_id_col': revision}


class ResultsCommunicationEvent(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    workflow_id = db.Column(db.Integer, db.ForeignKey('results_communication.id'), nullable=False, index=True)
    at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    actor = db.Column(db.String(250), nullable=False)
    action = db.Column(db.String(80), nullable=False)
    detail = db.Column(db.Text, nullable=False, default='')


class CertificateInstitutionGroup(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    year = db.Column(db.Integer, nullable=False, index=True)
    paper = db.Column(db.Boolean, nullable=False, default=False)
    digital = db.Column(db.Boolean, nullable=False, default=False)
    digital_decided = db.Column(db.Boolean, nullable=False, default=True, server_default=db.true())
    delivery = db.Column(db.String(30), nullable=False)
    shipping_payment = db.Column(db.Boolean, nullable=False, default=False)
    fees_payment = db.Column(db.Boolean, nullable=False, default=False)
    digital_status = db.Column(db.String(50), nullable=False, default='Pending')
    paper_status = db.Column(db.String(50), nullable=False, default='Pending')
    shipping_status = db.Column(db.String(60), nullable=False, default='Pending')
    fees_status = db.Column(db.String(50), nullable=False, default='Pending')
    initial_message_sent_at = db.Column(db.DateTime(timezone=True))
    initial_message_sent_by = db.Column(db.String(250))
    notification_sent_at = db.Column(db.DateTime(timezone=True))
    notification_sent_by = db.Column(db.String(250))
    ceremony_dates = db.Column(db.Text, nullable=False, default='[]')
    international_mode = db.Column(db.String(20), nullable=False, default='')
    recipient_id = db.Column(db.String(150), nullable=False, default='')
    recipient_phone = db.Column(db.String(100), nullable=False, default='')
    branch_name = db.Column(db.String(300), nullable=False, default='')
    full_address = db.Column(db.String(700), nullable=False, default='')
    label_file_id = db.Column(db.String(160), db.ForeignKey('attendance_document.file_id'))
    label_document = db.relationship('AttendanceDocument', foreign_keys=[label_file_id])
    certificates_record_file_id = db.Column(db.String(160), db.ForeignKey('attendance_document.file_id'))
    certificates_record = db.relationship('AttendanceDocument', foreign_keys=[certificates_record_file_id])
    archived = db.Column(db.Boolean, nullable=False, default=False, index=True)
    revision = db.Column(db.Integer, nullable=False, default=1)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))
    __mapper_args__ = {'version_id_col': revision}
    institutions = db.relationship('CertificateGroupInstitution', backref='group', cascade='all, delete-orphan', order_by='CertificateGroupInstitution.id')


class CertificateGroupInstitution(db.Model):
    __table_args__ = (db.UniqueConstraint('year', 'normalized_name', name='uq_certificate_institution_year'),)
    id = db.Column(db.Integer, primary_key=True)
    group_id = db.Column(db.Integer, db.ForeignKey('certificate_institution_group.id'), nullable=False, index=True)
    year = db.Column(db.Integer, nullable=False)
    name = db.Column(db.String(200), nullable=False)
    normalized_name = db.Column(db.String(400), nullable=False)


class CertificateGroupEvent(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    group_id = db.Column(db.Integer, db.ForeignKey('certificate_institution_group.id'), nullable=False, index=True)
    at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    actor = db.Column(db.String(250), nullable=False)
    action = db.Column(db.String(100), nullable=False)
    detail = db.Column(db.Text, nullable=False, default='')


class CertificateImportBatch(db.Model):
    id = db.Column(db.String(64), primary_key=True)
    owner = db.Column(db.String(250), nullable=False)
    year = db.Column(db.Integer, nullable=False)
    rows_json = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    imported_at = db.Column(db.DateTime(timezone=True))


class CertificateIssuanceSettings(db.Model):
    year = db.Column(db.Integer, primary_key=True)
    registration_payment_date = db.Column(db.Date)
    recess_enabled = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    recess_return_date = db.Column(db.Date)
    revision = db.Column(db.Integer, nullable=False, default=1)
    updated_by = db.Column(db.String(250))
    updated_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    __mapper_args__ = {'version_id_col': revision}
