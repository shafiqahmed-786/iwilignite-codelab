"""Notes REST API — partially implemented.

Candidate task: implement the endpoints marked CANDIDATE TASK below.
POST /api/notes is provided as a working example.
"""
from fastapi import Depends, FastAPI, HTTPException, Query
from sqlalchemy.orm import Session

from . import models
from .database import Base, engine, get_db
from .schemas import NoteCreate, NoteList, NoteOut, NoteUpdate

Base.metadata.create_all(bind=engine)

app = FastAPI(title="Notes API")


@app.get("/")
def root():
    return {"status": "ok", "service": "notes-api"}


@app.post("/api/notes", response_model=NoteOut, status_code=201)
def create_note(payload: NoteCreate, db: Session = Depends(get_db)):
    note = models.Note(title=payload.title, content=payload.content, tags=payload.tags)
    db.add(note)
    db.commit()
    db.refresh(note)
    return note


# CANDIDATE TASK: implement list with pagination (see instructions).
@app.get("/api/notes", response_model=NoteList)
def list_notes(page: int = Query(1, ge=1), page_size: int = Query(10, ge=1, le=100),
               db: Session = Depends(get_db)):
    raise HTTPException(status_code=501, detail="Not implemented yet")


# CANDIDATE TASK: implement search. NOTE: this route must stay ABOVE
# /api/notes/{note_id} or "search" will be captured as a note id.
@app.get("/api/notes/search", response_model=NoteList)
def search_notes(q: str = "", page: int = Query(1, ge=1),
                 page_size: int = Query(10, ge=1, le=100),
                 db: Session = Depends(get_db)):
    raise HTTPException(status_code=501, detail="Not implemented yet")


# CANDIDATE TASK: implement get-by-id with 404 handling.
@app.get("/api/notes/{note_id}", response_model=NoteOut)
def get_note(note_id: int, db: Session = Depends(get_db)):
    raise HTTPException(status_code=501, detail="Not implemented yet")


# CANDIDATE TASK: implement full update with 404 handling.
@app.put("/api/notes/{note_id}", response_model=NoteOut)
def update_note(note_id: int, payload: NoteUpdate, db: Session = Depends(get_db)):
    raise HTTPException(status_code=501, detail="Not implemented yet")


# CANDIDATE TASK: implement delete returning {"deleted": True, "id": note_id}.
@app.delete("/api/notes/{note_id}")
def delete_note(note_id: int, db: Session = Depends(get_db)):
    raise HTTPException(status_code=501, detail="Not implemented yet")
