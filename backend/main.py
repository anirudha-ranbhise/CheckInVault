from datetime import datetime, date, timezone
from typing import Optional, List
from fastapi import FastAPI, Depends, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import OAuth2PasswordRequestForm
from pydantic import BaseModel, EmailStr
from sqlalchemy.orm import Session

from database import Base, engine, get_db
from models import User, Employee, Attendance, LeaveRequest
from auth import (
    verify_password,
    get_password_hash,
    create_access_token,
    get_current_user,
    require_admin,
)

Base.metadata.create_all(bind=engine)

app = FastAPI(title="CheckInVault API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def seed_default_admin():
    db = next(get_db())
    try:
        admin_email = "admin@checkinvault.local"
        existing_admin = db.query(User).filter(User.email == admin_email).first()
        if not existing_admin:
            admin_user = User(
                email=admin_email,
                hashed_password=get_password_hash("Admin@123"),
                role="admin",
                is_active=True,
            )
            db.add(admin_user)
            db.commit()
    finally:
        db.close()


# --- Schemas ---
class TokenResponse(BaseModel):
    access_token: str
    token_type: str
    role: str


class EmployeeCreate(BaseModel):
    emp_code: str
    full_name: str
    department: str
    designation: str
    phone: Optional[str] = None
    base_salary: float = 0.0
    email: EmailStr
    password: str
    role: str = "employee"


class EmployeeUpdate(BaseModel):
    full_name: Optional[str] = None
    department: Optional[str] = None
    designation: Optional[str] = None
    phone: Optional[str] = None
    base_salary: Optional[float] = None
    status: Optional[str] = None


class EmployeeOut(BaseModel):
    id: int
    emp_code: str
    full_name: str
    department: str
    designation: str
    phone: Optional[str]
    base_salary: float
    join_date: date
    status: str

    class Config:
        from_attributes = True


class LeaveCreate(BaseModel):
    start_date: date
    end_date: date
    reason: str


class LeaveDecision(BaseModel):
    status: str  # "Approved" or "Rejected"


# --- Health & Auth ---
@app.get("/")
def root():
    return {"service": "CheckInVault", "status": "running"}


@app.post("/api/auth/login", response_model=TokenResponse)
def login(
    form_data: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)
):
    user = db.query(User).filter(User.email == form_data.username).first()
    if not user or not verify_password(form_data.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
        )
    token = create_access_token(data={"sub": user.email, "role": user.role})
    return {"access_token": token, "token_type": "bearer", "role": user.role}


# --- Employee Records (Admin-only create/update) ---
@app.post("/api/employees", response_model=EmployeeOut, status_code=status.HTTP_201_CREATED)
def create_employee(
    payload: EmployeeCreate,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    if db.query(User).filter(User.email == payload.email).first():
        raise HTTPException(status_code=400, detail="Email already registered")
    if db.query(Employee).filter(Employee.emp_code == payload.emp_code).first():
        raise HTTPException(status_code=400, detail="Employee code already exists")

    user = User(
        email=payload.email,
        hashed_password=get_password_hash(payload.password),
        role=payload.role if payload.role in ("admin", "employee") else "employee",
        is_active=True,
    )
    db.add(user)
    db.flush()

    emp = Employee(
        emp_code=payload.emp_code,
        full_name=payload.full_name,
        department=payload.department,
        designation=payload.designation,
        phone=payload.phone,
        base_salary=payload.base_salary,
        user_id=user.id,
    )
    db.add(emp)
    db.commit()
    db.refresh(emp)
    return emp


@app.get("/api/employees", response_model=List[EmployeeOut])
def list_employees(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if current_user.role == "admin":
        return db.query(Employee).all()
    emp = db.query(Employee).filter(Employee.user_id == current_user.id).first()
    return [emp] if emp else []


@app.patch("/api/employees/{emp_id}", response_model=EmployeeOut)
def update_employee(
    emp_id: int,
    payload: EmployeeUpdate,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    emp = db.query(Employee).filter(Employee.id == emp_id).first()
    if not emp:
        raise HTTPException(status_code=404, detail="Employee not found")
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(emp, field, value)
    db.commit()
    db.refresh(emp)
    return emp


# --- Attendance Clock-In / Clock-Out ---
@app.post("/api/attendance/clock-in")
def clock_in(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    emp = db.query(Employee).filter(Employee.user_id == current_user.id).first()
    if not emp:
        raise HTTPException(status_code=404, detail="No employee profile linked to this account")

    today = date.today()
    existing = (
        db.query(Attendance)
        .filter(Attendance.employee_id == emp.id, Attendance.date == today)
        .first()
    )
    if existing:
        raise HTTPException(status_code=400, detail="Already clocked in for today")

    now = datetime.now(timezone.utc)
    record = Attendance(
        employee_id=emp.id,
        date=today,
        clock_in=now,
        status="Present",
    )
    db.add(record)
    db.commit()
    db.refresh(record)
    return {"message": "Clocked in", "date": str(today), "clock_in": now.isoformat()}


@app.post("/api/attendance/clock-out")
def clock_out(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    emp = db.query(Employee).filter(Employee.user_id == current_user.id).first()
    if not emp:
        raise HTTPException(status_code=404, detail="No employee profile linked to this account")

    today = date.today()
    record = (
        db.query(Attendance)
        .filter(Attendance.employee_id == emp.id, Attendance.date == today)
        .first()
    )
    if not record or not record.clock_in:
        raise HTTPException(status_code=400, detail="You have not clocked in today")
    if record.clock_out:
        raise HTTPException(status_code=400, detail="Already clocked out for today")

    now = datetime.now(timezone.utc)
    record.clock_out = now
    db.commit()
    return {"message": "Clocked out", "date": str(today), "clock_out": now.isoformat()}


# --- Leave Requests & Admin Approval ---
@app.post("/api/leaves", status_code=status.HTTP_201_CREATED)
def request_leave(
    payload: LeaveCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    emp = db.query(Employee).filter(Employee.user_id == current_user.id).first()
    if not emp:
        raise HTTPException(status_code=404, detail="No employee profile linked to this account")
    if payload.end_date < payload.start_date:
        raise HTTPException(status_code=400, detail="End date cannot be before start date")

    leave = LeaveRequest(
        employee_id=emp.id,
        start_date=payload.start_date,
        end_date=payload.end_date,
        reason=payload.reason,
        status="Pending",
    )
    db.add(leave)
    db.commit()
    db.refresh(leave)
    return {"id": leave.id, "status": leave.status}


@app.patch("/api/leaves/{leave_id}")
def decide_leave(
    leave_id: int,
    payload: LeaveDecision,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    if payload.status not in ("Approved", "Rejected"):
        raise HTTPException(status_code=400, detail="Status must be Approved or Rejected")
    leave = db.query(LeaveRequest).filter(LeaveRequest.id == leave_id).first()
    if not leave:
        raise HTTPException(status_code=404, detail="Leave request not found")
    leave.status = payload.status
    db.commit()
    return {"id": leave.id, "status": leave.status}