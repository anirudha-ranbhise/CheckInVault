from sqlalchemy import Column, Integer, String, Float, Date, DateTime, ForeignKey, Boolean
from sqlalchemy.orm import relationship
from datetime import datetime, date
from database import Base


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String, unique=True, index=True, nullable=False)
    hashed_password = Column(String, nullable=False)
    role = Column(String, default="employee")  # "admin" or "employee"
    is_active = Column(Boolean, default=True)

    employee_profile = relationship("Employee", back_populates="user", uselist=False)


class Employee(Base):
    __tablename__ = "employees"

    id = Column(Integer, primary_key=True, index=True)
    emp_code = Column(String, unique=True, index=True, nullable=False)
    full_name = Column(String, nullable=False)
    department = Column(String, nullable=False)
    designation = Column(String, nullable=False)
    phone = Column(String, nullable=True)
    base_salary = Column(Float, default=0.0)
    join_date = Column(Date, default=date.today)
    status = Column(String, default="Active")  # Active or Inactive
    user_id = Column(Integer, ForeignKey("users.id"), unique=True, nullable=True)

    user = relationship("User", back_populates="employee_profile")
    attendance_logs = relationship("Attendance", back_populates="employee")
    leaves = relationship("LeaveRequest", back_populates="employee")


class Attendance(Base):
    __tablename__ = "attendance"

    id = Column(Integer, primary_key=True, index=True)
    employee_id = Column(Integer, ForeignKey("employees.id"), nullable=False)
    date = Column(Date, default=date.today, index=True)
    clock_in = Column(DateTime, nullable=True)
    clock_out = Column(DateTime, nullable=True)
    status = Column(String, default="Present")  # Present, Late, Half-Day, Absent
    remarks = Column(String, nullable=True)

    employee = relationship("Employee", back_populates="attendance_logs")


class LeaveRequest(Base):
    __tablename__ = "leave_requests"

    id = Column(Integer, primary_key=True, index=True)
    employee_id = Column(Integer, ForeignKey("employees.id"), nullable=False)
    start_date = Column(Date, nullable=False)
    end_date = Column(Date, nullable=False)
    reason = Column(String, nullable=False)
    status = Column(String, default="Pending")  # Pending, Approved, Rejected

    employee = relationship("Employee", back_populates="leaves")