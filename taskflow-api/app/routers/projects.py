from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Membership, Priority, Project, Role, Status, Task, User
from ..schemas import MemberAdd, Page, ProjectCreate, ProjectOut, TaskCreate, TaskOut, TaskUpdate
from ..security import get_current_user

router = APIRouter(prefix="/projects", tags=["projects"])


def get_membership(project_id: int, user: User, db: Session) -> Membership:
    """Authorisation check: 404 (not 403) for non-members, so project IDs are not leaked."""
    m = db.scalar(select(Membership).where(Membership.project_id == project_id, Membership.user_id == user.id))
    if m is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Project not found")
    return m


def require_owner(m: Membership) -> None:
    if m.role != Role.owner:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only project owners can do this")


@router.post("", response_model=ProjectOut, status_code=status.HTTP_201_CREATED)
def create_project(body: ProjectCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    project = Project(name=body.name, description=body.description)
    project.memberships.append(Membership(user_id=user.id, role=Role.owner))
    db.add(project)
    db.commit()
    return project


@router.get("", response_model=list[ProjectOut])
def list_projects(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    stmt = select(Project).join(Membership).where(Membership.user_id == user.id).order_by(Project.id)
    return db.scalars(stmt).all()


@router.delete("/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_project(project_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_owner(get_membership(project_id, user, db))
    db.delete(db.get(Project, project_id))
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{project_id}/members", status_code=status.HTTP_201_CREATED)
def add_member(project_id: int, body: MemberAdd, user: User = Depends(get_current_user),
               db: Session = Depends(get_db)) -> dict:
    require_owner(get_membership(project_id, user, db))
    invitee = db.scalar(select(User).where(User.email == body.email.lower()))
    if invitee is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No user with that email")
    if db.scalar(select(Membership).where(Membership.project_id == project_id, Membership.user_id == invitee.id)):
        raise HTTPException(status.HTTP_409_CONFLICT, "Already a member")
    db.add(Membership(project_id=project_id, user_id=invitee.id, role=body.role))
    db.commit()
    return {"user_id": invitee.id, "role": body.role}


# ---- tasks -----------------------------------------------------------------

def _check_assignee(project_id: int, assignee_id: int | None, db: Session) -> None:
    if assignee_id is None:
        return
    if not db.scalar(select(Membership).where(Membership.project_id == project_id,
                                              Membership.user_id == assignee_id)):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Assignee must be a project member")


def _get_task(project_id: int, task_id: int, db: Session) -> Task:
    task = db.get(Task, task_id)
    if task is None or task.project_id != project_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Task not found")
    return task


@router.post("/{project_id}/tasks", response_model=TaskOut, status_code=status.HTTP_201_CREATED)
def create_task(project_id: int, body: TaskCreate, user: User = Depends(get_current_user),
                db: Session = Depends(get_db)):
    get_membership(project_id, user, db)
    _check_assignee(project_id, body.assignee_id, db)
    task = Task(project_id=project_id, **body.model_dump())
    db.add(task)
    db.commit()
    return task


@router.get("/{project_id}/tasks", response_model=Page[TaskOut])
def list_tasks(
    project_id: int,
    status_: Status | None = Query(None, alias="status"),
    priority: Priority | None = None,
    assignee_id: int | None = None,
    q: str | None = Query(None, max_length=100, description="search in title"),
    sort: str = Query("-created_at", pattern="^-?(created_at|due_date|title)$"),
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    get_membership(project_id, user, db)
    stmt = select(Task).where(Task.project_id == project_id)
    if status_:
        stmt = stmt.where(Task.status == status_)
    if priority:
        stmt = stmt.where(Task.priority == priority)
    if assignee_id:
        stmt = stmt.where(Task.assignee_id == assignee_id)
    if q:
        stmt = stmt.where(Task.title.ilike(f"%{q}%"))
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    column = getattr(Task, sort.lstrip("-"))
    stmt = stmt.order_by(column.desc() if sort.startswith("-") else column.asc(), Task.id)
    items = db.scalars(stmt.limit(limit).offset(offset)).all()
    return Page[TaskOut](items=items, total=total, limit=limit, offset=offset)


@router.get("/{project_id}/tasks/{task_id}", response_model=TaskOut)
def get_task(project_id: int, task_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    get_membership(project_id, user, db)
    return _get_task(project_id, task_id, db)


@router.patch("/{project_id}/tasks/{task_id}", response_model=TaskOut)
def update_task(project_id: int, task_id: int, body: TaskUpdate, user: User = Depends(get_current_user),
                db: Session = Depends(get_db)):
    get_membership(project_id, user, db)
    task = _get_task(project_id, task_id, db)
    changes = body.model_dump(exclude_unset=True)
    if "assignee_id" in changes:
        _check_assignee(project_id, changes["assignee_id"], db)
    for field, value in changes.items():
        setattr(task, field, value)
    db.commit()
    return task


@router.delete("/{project_id}/tasks/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_task(project_id: int, task_id: int, user: User = Depends(get_current_user),
                db: Session = Depends(get_db)):
    get_membership(project_id, user, db)
    db.delete(_get_task(project_id, task_id, db))
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
