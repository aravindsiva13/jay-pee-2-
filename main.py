import os
import json
from datetime import datetime
from typing import List, Optional
from fastapi import FastAPI, Depends, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
from sqlalchemy import func
from dotenv import load_dotenv

# Import our modules
from database import get_db, create_tables
from models import (
    Task, TaskStatus, TaskPriority, 
    TaskCreate, TaskUpdate, TaskResponse, TaskStats,
    ChatMessage, ChatResponse
)
from agent import process_chat_message

# Load environment variables
load_dotenv()

# Create FastAPI app
app = FastAPI(
    title="AI Task Manager API",
    description="Task management with AI agent",
    version="1.0.0"
)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=[os.getenv("FRONTEND_URL", "http://localhost:3000")],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# WebSocket connection manager
class ConnectionManager:
    def __init__(self):
        self.active_connections: List[WebSocket] = []

    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        self.active_connections.append(websocket)

    def disconnect(self, websocket: WebSocket):
        if websocket in self.active_connections:
            self.active_connections.remove(websocket)

    async def send_personal_message(self, message: str, websocket: WebSocket):
        try:
            await websocket.send_text(message)
        except:
            self.disconnect(websocket)

    async def broadcast(self, message: str):
        dead_connections = []
        for connection in self.active_connections:
            try:
                await connection.send_text(message)
            except:
                dead_connections.append(connection)
        
        # Remove dead connections
        for connection in dead_connections:
            self.disconnect(connection)

manager = ConnectionManager()

# Create tables on startup
@app.on_event("startup")
async def startup_event():
    create_tables()
    print("🚀 AI Task Manager Backend Started")
    print(f"📚 API Docs: http://localhost:{os.getenv('API_PORT', 8000)}/docs")
    print(f"🔌 WebSocket: ws://localhost:{os.getenv('API_PORT', 8000)}/ws")

# Helper function to convert SQLAlchemy model to dict
def task_to_dict(task: Task) -> dict:
    return {
        "id": task.id,
        "title": task.title,
        "description": task.description,
        "status": task.status.value,
        "priority": task.priority.value,
        "due_date": task.due_date.isoformat() if task.due_date else None,
        "created_at": task.created_at.isoformat(),
        "updated_at": task.updated_at.isoformat()
    }

# Root endpoint
@app.get("/")
async def root():
    return {
        "message": "AI Task Manager API", 
        "status": "running",
        "version": "1.0.0",
        "docs": "/docs",
        "websocket": "/ws"
    }

# Health check
@app.get("/health")
async def health_check():
    return {"status": "healthy", "timestamp": datetime.now().isoformat()}

# ============================================================================
# TASK ENDPOINTS
# ============================================================================

@app.get("/api/tasks", response_model=List[TaskResponse])
async def get_tasks(
    status: Optional[str] = None,
    priority: Optional[str] = None,
    db: Session = Depends(get_db)
):
    """Get all tasks with optional filtering."""
    try:
        query = db.query(Task)
        
        if status:
            try:
                query = query.filter(Task.status == TaskStatus(status))
            except ValueError:
                raise HTTPException(status_code=400, detail=f"Invalid status: {status}")
        
        if priority:
            try:
                query = query.filter(Task.priority == TaskPriority(priority))
            except ValueError:
                raise HTTPException(status_code=400, detail=f"Invalid priority: {priority}")
        
        tasks = query.order_by(Task.created_at.desc()).all()
        return [TaskResponse.model_validate(task_to_dict(task)) for task in tasks]
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error fetching tasks: {str(e)}")

@app.get("/api/tasks/{task_id}", response_model=TaskResponse)
async def get_task(task_id: int, db: Session = Depends(get_db)):
    """Get a specific task by ID."""
    task = db.query(Task).filter(Task.id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    return TaskResponse.model_validate(task_to_dict(task))

@app.post("/api/tasks", response_model=TaskResponse)
async def create_task(task_data: TaskCreate, db: Session = Depends(get_db)):
    """Create a new task."""
    try:
        # Parse due_date if provided
        due_date_obj = None
        if task_data.due_date:
            try:
                due_date_obj = datetime.fromisoformat(task_data.due_date.replace('Z', '+00:00'))
            except ValueError:
                # Try parsing as date only
                try:
                    due_date_obj = datetime.strptime(task_data.due_date, '%Y-%m-%d')
                except ValueError:
                    pass
        
        # Create task
        task = Task(
            title=task_data.title,
            description=task_data.description or "",
            priority=TaskPriority(task_data.priority or "medium"),
            due_date=due_date_obj
        )
        
        db.add(task)
        db.commit()
        db.refresh(task)
        
        # Broadcast update via WebSocket
        await manager.broadcast(json.dumps({
            "type": "task_update",
            "payload": {"message": f"New task created: {task.title}"}
        }))
        
        return TaskResponse.model_validate(task_to_dict(task))
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=f"Error creating task: {str(e)}")

@app.patch("/api/tasks/{task_id}", response_model=TaskResponse)
async def update_task(task_id: int, updates: TaskUpdate, db: Session = Depends(get_db)):
    """Update an existing task."""
    task = db.query(Task).filter(Task.id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    
    try:
        # Apply updates
        if updates.title is not None:
            task.title = updates.title
        if updates.description is not None:
            task.description = updates.description
        if updates.status is not None:
            task.status = TaskStatus(updates.status)
        if updates.priority is not None:
            task.priority = TaskPriority(updates.priority)
        if updates.due_date is not None:
            if updates.due_date == "" or updates.due_date == "null":
                task.due_date = None
            else:
                try:
                    task.due_date = datetime.fromisoformat(updates.due_date.replace('Z', '+00:00'))
                except ValueError:
                    try:
                        task.due_date = datetime.strptime(updates.due_date, '%Y-%m-%d')
                    except ValueError:
                        pass
        
        # Update timestamp
        task.updated_at = datetime.now()
        
        db.commit()
        db.refresh(task)
        
        # Broadcast update via WebSocket
        await manager.broadcast(json.dumps({
            "type": "task_update",
            "payload": {"message": f"Task updated: {task.title}"}
        }))
        
        return TaskResponse.model_validate(task_to_dict(task))
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=f"Error updating task: {str(e)}")

@app.delete("/api/tasks/{task_id}")
async def delete_task(task_id: int, db: Session = Depends(get_db)):
    """Delete a task."""
    task = db.query(Task).filter(Task.id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    
    try:
        task_title = task.title
        db.delete(task)
        db.commit()
        
        # Broadcast update via WebSocket
        await manager.broadcast(json.dumps({
            "type": "task_update",
            "payload": {"message": f"Task deleted: {task_title}"}
        }))
        
        return {"message": "Task deleted successfully", "deleted_task": task_title}
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Error deleting task: {str(e)}")

@app.get("/api/tasks/stats", response_model=TaskStats)
async def get_task_stats(db: Session = Depends(get_db)):
    """Get task statistics."""
    try:
        total = db.query(Task).count()
        active = db.query(Task).filter(Task.status == TaskStatus.active).count()
        completed = db.query(Task).filter(Task.status == TaskStatus.completed).count()
        
        # Calculate overdue tasks
        now = datetime.now()
        overdue = db.query(Task).filter(
            Task.status == TaskStatus.active,
            Task.due_date < now
        ).count()
        
        return TaskStats(
            total=total,
            active=active,
            completed=completed,
            overdue=overdue
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error fetching stats: {str(e)}")

@app.get("/api/tasks/search")
async def search_tasks(q: str, db: Session = Depends(get_db)):
    """Search tasks by title or description."""
    try:
        tasks = db.query(Task).filter(
            (Task.title.ilike(f"%{q}%")) | (Task.description.ilike(f"%{q}%"))
        ).order_by(Task.created_at.desc()).all()
        
        return [TaskResponse.model_validate(task_to_dict(task)) for task in tasks]
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error searching tasks: {str(e)}")

# ============================================================================
# CHAT ENDPOINTS
# ============================================================================

@app.post("/api/chat", response_model=ChatResponse)
async def chat_with_agent(message: ChatMessage, db: Session = Depends(get_db)):
    """Process a chat message through the AI agent."""
    try:
        # Process message through agent
        result = await process_chat_message(message.message)
        
        # Broadcast chat response via WebSocket
        await manager.broadcast(json.dumps({
            "type": "chat",
            "payload": result
        }))
        
        return ChatResponse(
            response=result["response"],
            actions=result.get("actions", [])
        )
    except Exception as e:
        error_response = f"Sorry, I encountered an error: {str(e)}"
        print(f"Chat error: {e}")
        return ChatResponse(response=error_response, actions=[])

# ============================================================================
# WEBSOCKET ENDPOINT
# ============================================================================

@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    """WebSocket endpoint for real-time communication."""
    await manager.connect(websocket)
    print(f"✅ WebSocket client connected. Total connections: {len(manager.active_connections)}")
    
    try:
        while True:
            # Receive message from client
            data = await websocket.receive_text()
            print(f"📨 Received WebSocket message: {data}")
            
            try:
                message_data = json.loads(data)
                
                if "message" in message_data:
                    # Process chat message
                    result = await process_chat_message(message_data["message"])
                    
                    # Send response back to the specific client
                    await manager.send_personal_message(json.dumps({
                        "type": "chat",
                        "payload": result
                    }), websocket)
                    
                    # Broadcast task update to all clients if actions were performed
                    if result.get("actions"):
                        await manager.broadcast(json.dumps({
                            "type": "task_update",
                            "payload": {"message": "Tasks updated via chat"}
                        }))
                        
            except json.JSONDecodeError:
                await manager.send_personal_message(json.dumps({
                    "type": "error",
                    "payload": {"message": "Invalid JSON format"}
                }), websocket)
            except Exception as e:
                print(f"Error processing WebSocket message: {e}")
                await manager.send_personal_message(json.dumps({
                    "type": "error", 
                    "payload": {"message": f"Error processing message: {str(e)}"}
                }), websocket)
                
    except WebSocketDisconnect:
        manager.disconnect(websocket)
        print(f"❌ WebSocket client disconnected. Total connections: {len(manager.active_connections)}")
    except Exception as e:
        print(f"WebSocket error: {e}")
        manager.disconnect(websocket)

# ============================================================================
# DEVELOPMENT ENDPOINTS
# ============================================================================

@app.post("/api/dev/seed")
async def seed_database(db: Session = Depends(get_db)):
    """Seed the database with sample tasks (development only)."""
    if os.getenv("DEBUG", "False").lower() != "true":
        raise HTTPException(status_code=403, detail="Only available in debug mode")
    
    try:
        # Clear existing tasks
        db.query(Task).delete()
        
        # Sample tasks
        sample_tasks = [
            Task(
                title="Review project proposal",
                description="Go through the Q4 project proposal and provide feedback",
                status=TaskStatus.active,
                priority=TaskPriority.high,
                due_date=datetime.now()
            ),
            Task(
                title="Buy groceries",
                description="Milk, eggs, bread, and vegetables",
                status=TaskStatus.active,
                priority=TaskPriority.medium,
                due_date=datetime.now()
            ),
            Task(
                title="Call dentist",
                description="Schedule routine cleaning appointment",
                status=TaskStatus.completed,
                priority=TaskPriority.low
            ),
            Task(
                title="Prepare presentation",
                description="Create slides for the quarterly review meeting",
                status=TaskStatus.active,
                priority=TaskPriority.high
            ),
            Task(
                title="Update resume",
                description="Add recent projects and skills to resume",
                status=TaskStatus.active,
                priority=TaskPriority.low
            )
        ]
        
        for task in sample_tasks:
            db.add(task)
        
        db.commit()
        
        # Broadcast update
        await manager.broadcast(json.dumps({
            "type": "task_update",
            "payload": {"message": "Database seeded with sample tasks"}
        }))
        
        return {"message": f"Database seeded with {len(sample_tasks)} sample tasks"}
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Error seeding database: {str(e)}")

@app.get("/api/dev/reset")
async def reset_database(db: Session = Depends(get_db)):
    """Reset the database (development only)."""
    if os.getenv("DEBUG", "False").lower() != "true":
        raise HTTPException(status_code=403, detail="Only available in debug mode")
    
    try:
        # Clear all tasks
        db.query(Task).delete()
        db.commit()
        
        # Broadcast update
        await manager.broadcast(json.dumps({
            "type": "task_update",
            "payload": {"message": "Database reset"}
        }))
        
        return {"message": "Database reset successfully"}
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Error resetting database: {str(e)}")

@app.get("/api/dev/status")
async def dev_status():
    """Get development status info."""
    if os.getenv("DEBUG", "False").lower() != "true":
        raise HTTPException(status_code=403, detail="Only available in debug mode")
    
    return {
        "debug_mode": True,
        "websocket_connections": len(manager.active_connections),
        "database_url": os.getenv("DATABASE_URL", "Not set"),
        "gemini_api_configured": bool(os.getenv("GOOGLE_API_KEY")),
        "frontend_url": os.getenv("FRONTEND_URL", "Not set"),
        "timestamp": datetime.now().isoformat()
    }

# ============================================================================
# ERROR HANDLERS
# ============================================================================

@app.exception_handler(404)
async def not_found_handler(request, exc):
    return {"error": "Not found", "detail": "The requested resource was not found"}

@app.exception_handler(500)
async def internal_error_handler(request, exc):
    return {"error": "Internal server error", "detail": "An unexpected error occurred"}

# ============================================================================
# RUN THE APP
# ============================================================================

if __name__ == "__main__":
    import uvicorn
    
    host = os.getenv("API_HOST", "0.0.0.0")
    port = int(os.getenv("API_PORT", 8000))
    debug = os.getenv("DEBUG", "True").lower() == "true"
    
    print("🤖 Starting AI Task Manager Backend...")
    print(f"🌐 Host: {host}:{port}")
    print(f"🔧 Debug: {debug}")
    print(f"🔑 Gemini API: {'✅ Configured' if os.getenv('GOOGLE_API_KEY') else '❌ Missing'}")
    
    uvicorn.run(
        "main:app",
        host=host,
        port=port,
        reload=debug,
        log_level="info" if debug else "warning"
    )