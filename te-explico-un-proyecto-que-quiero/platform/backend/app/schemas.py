from datetime import datetime

from pydantic import BaseModel, EmailStr, Field, field_validator

from .models import AppointmentStatus, UserRole


class AuthClinicChoiceOut(BaseModel):
    clinic_id: str | None = None
    clinic_name: str | None = None
    user_id: str
    email: str
    name: str
    role: UserRole


class TokenOut(BaseModel):
    access_token: str | None = None
    token_type: str = "bearer"
    clinic_id: str | None = None
    subscription_status: str | None = None
    checkout_url: str | None = None
    force_password_change: bool = False
    requires_clinic_selection: bool = False
    choices: list[AuthClinicChoiceOut] = Field(default_factory=list)
    email: str | None = None
    name: str | None = None


class ClinicRegisterIn(BaseModel):
    clinic_name: str = Field(min_length=2, max_length=180)
    email: EmailStr
    clinic_email: EmailStr
    password: str = Field(min_length=8, max_length=160)
    phone: str | None = None
    owner_name: str = Field(min_length=2, max_length=160)
    plan: str = "trial"
    billing_name: str | None = None
    billing_email: EmailStr | None = None
    tax_id: str | None = None
    billing_address: str | None = None
    working_days: list[str] | None = None
    opening_start: str | None = Field(default=None, pattern=r"^\d{2}:\d{2}$")
    opening_end: str | None = Field(default=None, pattern=r"^\d{2}:\d{2}$")
    google_id_token: str | None = None


class LoginIn(BaseModel):
    email: str = Field(min_length=1, max_length=255)
    password: str
    clinic_id: str | None = None
    clinic_email: str | None = Field(default=None, max_length=255)


class GoogleConfigOut(BaseModel):
    enabled: bool
    client_id: str | None = None


class GoogleTokenIn(BaseModel):
    id_token: str = Field(min_length=20)
    clinic_id: str | None = None


class GoogleClinicChoiceOut(BaseModel):
    clinic_id: str | None = None
    clinic_name: str | None = None
    user_id: str
    email: str
    name: str
    role: UserRole


class GoogleAuthOut(BaseModel):
    access_token: str | None = None
    token_type: str = "bearer"
    clinic_id: str | None = None
    subscription_status: str | None = None
    force_password_change: bool = False
    requires_clinic_selection: bool = False
    choices: list[GoogleClinicChoiceOut] = Field(default_factory=list)
    email: str | None = None
    name: str | None = None


class GoogleProfileOut(BaseModel):
    email: EmailStr
    name: str | None = None
    google_sub: str
    email_verified: bool


class GooglePasswordRecoveryVerifyOut(BaseModel):
    email: EmailStr
    name: str | None = None
    requires_clinic_selection: bool = False
    choices: list[GoogleClinicChoiceOut] = Field(default_factory=list)


class GooglePasswordRecoverySetIn(BaseModel):
    id_token: str = Field(min_length=20)
    new_password: str = Field(min_length=8, max_length=160)
    clinic_id: str | None = None


class AccessRecoveryRequestIn(BaseModel):
    email: EmailStr
    clinic_email: EmailStr | None = None


class AccessRecoveryRequestOut(BaseModel):
    id: str
    clinic_id: str | None = None
    user_id: str | None = None
    user_email: str
    status: str
    requested_at: datetime
    resolved_at: datetime | None = None


class PasswordChangeIn(BaseModel):
    current_password: str
    new_password: str = Field(min_length=8, max_length=160)


class ClinicOut(BaseModel):
    id: str
    name: str
    email: str
    phone: str | None = None
    billing_name: str | None = None
    billing_email: EmailStr | None = None
    tax_id: str | None = None
    billing_address: str | None = None
    invoice_prefix: str = "KL"
    invoice_logo_url: str | None = None
    subscription_plan: str = "trial"
    subscription_status: str = "trialing"
    current_period_end: datetime | None = None
    trial_ends_at: datetime | None = None
    working_days: str | None = "mon,tue,wed,thu,fri"
    opening_start: str | None = "09:00"
    opening_end: str | None = "20:00"

    model_config = {"from_attributes": True}


class ClinicSettingsUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=180)
    email: EmailStr | None = None
    phone: str | None = None
    working_days: list[str] | None = None
    opening_start: str | None = Field(default=None, pattern=r"^\d{2}:\d{2}$")
    opening_end: str | None = Field(default=None, pattern=r"^\d{2}:\d{2}$")

    @field_validator("working_days")
    @classmethod
    def validate_working_days(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return value
        allowed = {"mon", "tue", "wed", "thu", "fri", "sat", "sun"}
        cleaned = []
        for item in value:
            if item not in allowed:
                raise ValueError("Invalid working day")
            if item not in cleaned:
                cleaned.append(item)
        if not cleaned:
            raise ValueError("At least one working day is required")
        return cleaned


class ClinicDataBlobIn(BaseModel):
    data_json: str = "null"
    expected_revision: str | None = None
    draft_revision: str | None = None


class NoteDraftIn(BaseModel):
    expected_revision: str = Field(min_length=1, max_length=64)
    reason: str = Field(max_length=4000)
    content: str = Field(max_length=200000)


class ClinicDataBlobOut(BaseModel):
    revision: str | None = None
    key: str
    data_json: str = "null"
    updated_at: datetime | None = None


class ReminderStatusIn(BaseModel):
    appointment_id: str = Field(min_length=1, max_length=80)
    reminder_key: str = Field(min_length=1, max_length=180)
    status: str = Field(pattern="^(pending|prepared|sent|failed|skipped|cancelled|handled)$")
    channel: str = Field(default="whatsapp", max_length=30)
    reminder_type: str = Field(default="manual", max_length=60)
    patient_id: str | None = Field(default=None, max_length=80)
    sent_at: datetime | None = None
    metadata_json: str | None = None


class ReminderStatusOut(BaseModel):
    id: str
    clinic_id: str
    appointment_id: str
    reminder_key: str
    status: str
    channel: str
    reminder_type: str
    patient_id: str | None = None
    updated_by_id: str | None = None
    updated_by_name: str | None = None
    sent_at: datetime | None = None
    metadata_json: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None

    model_config = {"from_attributes": True}


class UserOut(BaseModel):
    id: str
    clinic_id: str | None = None
    practitioner_id: str | None = None
    name: str
    email: str
    role: UserRole
    active: bool
    force_password_change: bool = False

    model_config = {"from_attributes": True}


class MeOut(BaseModel):
    user: UserOut
    clinic: ClinicOut | None = None


class UserCreate(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    email: EmailStr
    password: str = Field(min_length=8, max_length=160)
    role: UserRole = UserRole.staff
    active: bool = True
    practitioner_id: str | None = None


class UserUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    email: EmailStr | None = None
    password: str | None = Field(default=None, min_length=8, max_length=160)
    role: UserRole | None = None
    active: bool | None = None
    practitioner_id: str | None = None


class AuditLogOut(BaseModel):
    id: str
    clinic_id: str | None = None
    user_id: str | None = None
    action: str
    resource_type: str
    resource_id: str | None = None
    result: str = "success"
    origin: str | None = None
    ip_address: str | None = None
    user_agent: str | None = None
    metadata_json: str | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


class SuperAdminOverviewOut(BaseModel):
    total_clinics: int
    active_clinics: int
    trialing_clinics: int
    past_due_clinics: int
    total_users: int
    failed_logins_24h: int
    activity_24h: int


class SuperAdminClinicOut(BaseModel):
    id: str
    name: str
    email: str
    phone: str | None = None
    subscription_plan: str = "trial"
    subscription_status: str = "trialing"
    stripe_price_id: str | None = None
    trial_ends_at: datetime | None = None
    current_period_end: datetime | None = None
    created_at: datetime
    users_count: int = 0
    last_activity_at: datetime | None = None


class SuperAdminUserOut(BaseModel):
    id: str
    clinic_id: str | None = None
    clinic_name: str | None = None
    name: str
    email: str
    role: UserRole
    active: bool
    force_password_change: bool = False
    created_at: datetime
    last_access_at: datetime | None = None
    last_failed_login_at: datetime | None = None
    access_status: str = "ok"


class SuperAdminAuditLogOut(AuditLogOut):
    clinic_name: str | None = None
    user_name: str | None = None
    user_email: str | None = None


class SuperAdminUserUpdateIn(BaseModel):
    role: UserRole | None = None
    active: bool | None = None


class SuperAdminPasswordResetOut(BaseModel):
    user_id: str
    temporary_password: str
    force_password_change: bool = True


class AccessEmailRequestIn(BaseModel):
    purpose: str = Field(default="invite", pattern="^(invite|reset)$")


class AccessEmailOut(BaseModel):
    ok: bool = True
    user_id: str
    email: EmailStr
    email_sent: bool
    brevo_configured: bool
    expires_at: datetime
    activation_url: str | None = None


class AccessTokenPasswordSetIn(BaseModel):
    token: str = Field(min_length=20, max_length=500)
    new_password: str = Field(min_length=8, max_length=160)


class SuperAdminClinicUpdateIn(BaseModel):
    subscription_status: str | None = Field(default=None, max_length=40)
    subscription_plan: str | None = Field(default=None, max_length=40)
    stripe_price_id: str | None = Field(default=None, max_length=120)
    trial_ends_at: datetime | None = None
    current_period_end: datetime | None = None


class SuperAdminClinicDeleteIn(BaseModel):
    confirm_name: str = Field(min_length=2, max_length=180)
    confirm_phrase: str = Field(min_length=8, max_length=40)


class SuperAdminAccessIssueOut(BaseModel):
    id: str
    clinic_id: str | None = None
    clinic_name: str | None = None
    user_id: str | None = None
    user_email: str | None = None
    practitioner_id: str | None = None
    severity: str
    issue_type: str
    message: str
    recommended_action: str
    created_at: datetime | None = None


class SuperAdminRepairAccessOut(BaseModel):
    clinic_id: str
    user_id: str
    user_email: str
    temporary_password: str
    actions: list[str]
    force_password_change: bool = True


class SuperAdminPractitionerAccessOut(BaseModel):
    practitioner_id: str
    user_id: str
    user_email: str
    temporary_password: str
    actions: list[str]
    force_password_change: bool = True


class SuperAdminSupportTicketOut(BaseModel):
    id: str
    clinic_id: str | None = None
    clinic_name: str | None = None
    user_id: str | None = None
    user_email: str | None = None
    issue_key: str | None = None
    title: str
    description: str | None = None
    priority: str
    status: str
    history: list[dict] = []
    created_at: datetime
    updated_at: datetime | None = None


class SuperAdminSupportTicketCreateIn(BaseModel):
    clinic_id: str | None = None
    user_id: str | None = None
    issue_key: str | None = Field(default=None, max_length=220)
    title: str = Field(min_length=2, max_length=220)
    description: str | None = None
    priority: str = Field(default="medium", max_length=30)
    status: str = Field(default="open", max_length=30)


class SuperAdminSupportTicketUpdateIn(BaseModel):
    status: str | None = Field(default=None, max_length=30)
    priority: str | None = Field(default=None, max_length=30)
    note: str | None = Field(default=None, max_length=500)


class PlanOut(BaseModel):
    id: str
    name: str
    price_eur: int
    interval: str = "month"
    price_id: str | None = None
    checkout_enabled: bool = False
    recommended: bool = False


class BillingStatusOut(BaseModel):
    clinic_id: str
    plan: str
    status: str
    stripe_configured: bool
    stripe_customer_id: str | None = None
    stripe_subscription_id: str | None = None
    current_period_end: datetime | None = None
    trial_ends_at: datetime | None = None
    billing_name: str | None = None
    billing_email: EmailStr | None = None
    tax_id: str | None = None
    billing_address: str | None = None
    invoice_prefix: str = "KL"
    invoice_logo_url: str | None = None


class BillingProfileUpdate(BaseModel):
    billing_name: str | None = None
    billing_email: EmailStr | None = None
    tax_id: str | None = None
    billing_address: str | None = None
    invoice_prefix: str | None = Field(default=None, max_length=20)
    invoice_logo_url: str | None = None


class CheckoutSessionCreate(BaseModel):
    plan: str = "kliniaplan"


class BillingSessionOut(BaseModel):
    url: str
    provider: str = "stripe"
    demo_mode: bool = False


class PatientBase(BaseModel):
    name: str = Field(min_length=1, max_length=180)
    phone: str | None = None
    email: EmailStr | None = None
    status: str = "Activo"
    alert: str | None = None
    metadata_json: str | None = None


class PatientCreate(PatientBase):
    pass


class PatientUpdate(BaseModel):
    expected_updated_at: datetime | None = None
    name: str | None = Field(default=None, min_length=1, max_length=180)
    phone: str | None = None
    email: EmailStr | None = None
    status: str | None = None
    alert: str | None = None
    metadata_json: str | None = None


class PatientOut(PatientBase):
    id: str
    updated_at: datetime | None = None

    model_config = {"from_attributes": True}



class LegalRepresentativeBase(BaseModel):
    first_name: str = Field(min_length=1, max_length=120)
    last_name: str = Field(min_length=1, max_length=180)
    document_type: str | None = Field(default=None, max_length=30)
    document_number: str | None = Field(default=None, max_length=80)
    birth_date: str | None = Field(default=None, max_length=10)
    phone: str | None = Field(default=None, max_length=40)
    email: EmailStr | None = None
    address: str | None = None
    relationship_type: str = Field(default="legal_guardian", max_length=40)
    relationship_other: str | None = Field(default=None, max_length=120)
    can_sign_consents: bool = False
    receives_reminders: bool = False
    receives_invoices: bool = False
    is_financial_responsible: bool = False
    is_primary_contact: bool = False
    is_active: bool = True
    notes: str | None = None


class LegalRepresentativeCreate(LegalRepresentativeBase):
    pass


class LegalRepresentativeUpdate(BaseModel):
    first_name: str | None = Field(default=None, min_length=1, max_length=120)
    last_name: str | None = Field(default=None, min_length=1, max_length=180)
    document_type: str | None = Field(default=None, max_length=30)
    document_number: str | None = Field(default=None, max_length=80)
    birth_date: str | None = Field(default=None, max_length=10)
    phone: str | None = Field(default=None, max_length=40)
    email: EmailStr | None = None
    address: str | None = None
    relationship_type: str | None = Field(default=None, max_length=40)
    relationship_other: str | None = Field(default=None, max_length=120)
    can_sign_consents: bool | None = None
    receives_reminders: bool | None = None
    receives_invoices: bool | None = None
    is_financial_responsible: bool | None = None
    is_primary_contact: bool | None = None
    is_active: bool | None = None
    notes: str | None = None


class LegalRepresentativeOut(LegalRepresentativeBase):
    id: str
    patient_id: str
    created_at: datetime | None = None
    updated_at: datetime | None = None

    model_config = {"from_attributes": True}


class LegalRepresentativeDocumentCreate(BaseModel):
    document_type: str = Field(default="other", max_length=40)
    file_name: str = Field(min_length=1, max_length=255)
    mime_type: str = Field(min_length=1, max_length=120)
    data_url: str = Field(min_length=1, max_length=3_000_000)


class LegalRepresentativeDocumentOut(LegalRepresentativeDocumentCreate):
    id: str
    patient_id: str
    representative_id: str
    created_at: datetime | None = None

    model_config = {"from_attributes": True}


class ClinicalTemplateBase(BaseModel):
    name: str = Field(min_length=1, max_length=180)
    category: str | None = Field(default=None, max_length=120)
    content: str = Field(min_length=1)
    active: bool = True


class ClinicalTemplateCreate(ClinicalTemplateBase):
    pass


class ClinicalTemplateUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=180)
    category: str | None = Field(default=None, max_length=120)
    content: str | None = Field(default=None, min_length=1)
    active: bool | None = None


class ClinicalTemplateOut(ClinicalTemplateBase):
    id: str
    created_at: datetime | None = None
    updated_at: datetime | None = None

    model_config = {"from_attributes": True}


class PractitionerBase(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    specialty: str | None = None
    color: str = "#168776"
    commission_rate: float = Field(default=0, ge=0)
    monthly_target_cents: int = 0
    availability_start: str = "08:00"
    availability_end: str = "14:00"
    availability_start_2: str | None = None
    availability_end_2: str | None = None
    active: bool = True
    metadata_json: str | None = None


class PractitionerCreate(PractitionerBase):
    pass


class PractitionerUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    specialty: str | None = None
    color: str | None = None
    commission_rate: float | None = Field(default=None, ge=0)
    monthly_target_cents: int | None = None
    availability_start: str | None = None
    availability_end: str | None = None
    availability_start_2: str | None = None
    availability_end_2: str | None = None
    active: bool | None = None
    metadata_json: str | None = None


class PractitionerOut(PractitionerBase):
    id: str
    user_id: str | None = None

    model_config = {"from_attributes": True}


class RoomBase(BaseModel):
    name: str
    type: str | None = None
    active: bool = True


class RoomCreate(RoomBase):
    pass


class RoomUpdate(BaseModel):
    name: str | None = None
    type: str | None = None
    active: bool | None = None


class RoomOut(RoomBase):
    id: str

    model_config = {"from_attributes": True}


class ServiceBase(BaseModel):
    name: str
    description: str | None = None
    duration_minutes: int = 60
    price_cents: int = 0
    type: str = "individual"
    capacity: int = 1
    monthly_price_cents: int = 0
    drop_in_price_cents: int = 0
    commission_per_patient: int = 0
    active: bool = True


class ServiceCreate(ServiceBase):
    pass


class ServiceUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    duration_minutes: int | None = None
    price_cents: int | None = None
    type: str | None = None
    capacity: int | None = None
    monthly_price_cents: int | None = None
    drop_in_price_cents: int | None = None
    commission_per_patient: int | None = None
    active: bool | None = None


class ServiceOut(ServiceBase):
    id: str

    model_config = {"from_attributes": True}


class AppointmentBase(BaseModel):
    patient_id: str
    practitioner_id: str
    room_id: str
    service_id: str
    date: str
    start: str
    end: str
    status: AppointmentStatus = AppointmentStatus.confirmed
    internal_notes: str | None = None
    metadata_json: str | None = None


class AppointmentCreate(AppointmentBase):
    pass


class AppointmentUpdate(BaseModel):
    patient_id: str | None = None
    practitioner_id: str | None = None
    room_id: str | None = None
    service_id: str | None = None
    date: str | None = None
    start: str | None = None
    end: str | None = None
    status: AppointmentStatus | None = None
    internal_notes: str | None = None
    metadata_json: str | None = None


class AppointmentPaymentUpdate(BaseModel):
    payment_status: str = Field(pattern="^(unpaid|cash|card)$")
    amount_cents: int | None = Field(default=None, ge=0)


class AppointmentOut(AppointmentBase):
    id: str

    model_config = {"from_attributes": True}


class ManualBillingMovementBase(BaseModel):
    type: str = Field(pattern="^(charge|payment)$")
    date: str = Field(min_length=10, max_length=10)
    amount_cents: int = Field(gt=0)
    concept: str = Field(min_length=1, max_length=240)
    created_by_name: str | None = Field(default=None, max_length=160)
    metadata_json: str | None = None


class ManualBillingMovementCreate(ManualBillingMovementBase):
    pass


class ManualBillingMovementUpdate(BaseModel):
    type: str | None = Field(default=None, pattern="^(charge|payment)$")
    date: str | None = Field(default=None, min_length=10, max_length=10)
    amount_cents: int | None = Field(default=None, gt=0)
    concept: str | None = Field(default=None, min_length=1, max_length=240)
    created_by_name: str | None = Field(default=None, max_length=160)
    metadata_json: str | None = None


class ManualBillingMovementOut(ManualBillingMovementBase):
    id: str
    user_id: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None

    model_config = {"from_attributes": True}


class AttendanceRecordOut(BaseModel):
    id: str
    practitioner_id: str
    user_id: str | None = None
    date: str
    clock_in_at: datetime | None = None
    clock_out_at: datetime | None = None
    metadata_json: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None

    model_config = {"from_attributes": True}


class AttendanceClockIn(BaseModel):
    practitioner_id: str
    action: str = Field(pattern="^(in|out)$")


class DemoAccessCreate(BaseModel):
    client_id: str | None = Field(default=None, max_length=80)


class DemoAccessOut(BaseModel):
    client_id: str
    expires_at: datetime
    sessions_used: int
    max_sessions_per_day: int
