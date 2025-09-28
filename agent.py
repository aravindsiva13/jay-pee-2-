import os
import json
from datetime import datetime, timedelta
from typing import List, Dict, Any, Optional, TypedDict, Annotated
from sqlalchemy.orm import Session
from database import get_db
from models import Task, TaskStatus, TaskPriority

# LangGraph and LangChain imports
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_core.messages import HumanMessage, AIMessage, SystemMessage
from langchain_core.tools import tool
from langgraph.graph import StateGraph, MessagesState, START, END
from langgraph.prebuilt import ToolNode
from langgraph.checkpoint.memory import MemorySaver

# Initialize Gemini LLM
llm = ChatGoogleGenerativeAI(
    model="gemini-pro",
    google_api_key=os.getenv("GOOGLE_API_KEY"),
    temperature=0.1
)

# Define the agent state
class AgentState(TypedDict):
    messages: Annotated[list, "The messages in the conversation"]
    
# LangGraph Tools (as required by assignment)
@tool
def create_task(title: str, description: str = "", priority: str = "medium", due_date: str = None) -> Dict[str, Any]:
    """Create a new task with the given parameters.
    
    Args:
        title: The task title (required)
        description: Task description (optional)
        priority: Task priority - high, medium, or low (default: medium)
        due_date: Due date in format 'today', 'tomorrow', 'next week', or YYYY-MM-DD (optional)
    
    Returns:
        Dictionary with success status and task data
    """
    try:
        db = next(get_db())
        
        # Parse due_date
        due_date_obj = None
        if due_date:
            try:
                if due_date.lower() == "today":
                    due_date_obj = datetime.now()
                elif due_date.lower() == "tomorrow":
                    due_date_obj = datetime.now() + timedelta(days=1)
                elif due_date.lower() == "next week":
                    due_date_obj = datetime.now() + timedelta(days=7)
                else:
                    # Try parsing as ISO date
                    due_date_obj = datetime.fromisoformat(due_date.replace('Z', '+00:00'))
            except:
                due_date_obj = None
        
        # Validate priority
        if priority not in ["high", "medium", "low"]:
            priority = "medium"
        
        # Create task
        task = Task(
            title=title,
            description=description,
            priority=TaskPriority(priority),
            due_date=due_date_obj
        )
        
        db.add(task)
        db.commit()
        db.refresh(task)
        
        return {
            "success": True,
            "message": f"Created task '{title}' with {priority} priority",
            "task": {
                "id": task.id,
                "title": task.title,
                "description": task.description,
                "status": task.status.value,
                "priority": task.priority.value,
                "due_date": task.due_date.isoformat() if task.due_date else None,
                "created_at": task.created_at.isoformat(),
                "updated_at": task.updated_at.isoformat()
            }
        }
    except Exception as e:
        return {"success": False, "error": str(e)}
    finally:
        db.close()

@tool
def update_task(task_id: int = None, title_match: str = None, **updates) -> Dict[str, Any]:
    """Update a task by ID or title match. Supports toggling task status.
    
    Args:
        task_id: Task ID to update (optional)
        title_match: Part of task title to match (optional)
        **updates: Fields to update (title, description, status, priority, due_date)
    
    Returns:
        Dictionary with success status and updated task data
    """
    try:
        db = next(get_db())
        
        # Find task
        if task_id:
            task = db.query(Task).filter(Task.id == task_id).first()
        elif title_match:
            task = db.query(Task).filter(Task.title.ilike(f"%{title_match}%")).first()
        else:
            return {"success": False, "error": "No task identifier provided"}
        
        if not task:
            return {"success": False, "error": "Task not found"}
        
        # Apply updates
        for key, value in updates.items():
            if hasattr(task, key) and value is not None:
                if key == "status":
                    task.status = TaskStatus(value)
                elif key == "priority":
                    task.priority = TaskPriority(value)
                elif key == "due_date" and value:
                    try:
                        task.due_date = datetime.fromisoformat(value.replace('Z', '+00:00'))
                    except:
                        pass
                else:
                    setattr(task, key, value)
        
        task.updated_at = datetime.now()
        db.commit()
        db.refresh(task)
        
        return {
            "success": True,
            "message": f"Updated task '{task.title}'",
            "task": {
                "id": task.id,
                "title": task.title,
                "description": task.description,
                "status": task.status.value,
                "priority": task.priority.value,
                "due_date": task.due_date.isoformat() if task.due_date else None,
                "created_at": task.created_at.isoformat(),
                "updated_at": task.updated_at.isoformat()
            }
        }
    except Exception as e:
        return {"success": False, "error": str(e)}
    finally:
        db.close()

@tool
def delete_task(task_id: int = None, title_match: str = None) -> Dict[str, Any]:
    """Delete a task by ID or title match.
    
    Args:
        task_id: Task ID to delete (optional)
        title_match: Part of task title to match (optional)
    
    Returns:
        Dictionary with success status and deleted task info
    """
    try:
        db = next(get_db())
        
        # Find task
        if task_id:
            task = db.query(Task).filter(Task.id == task_id).first()
        elif title_match:
            task = db.query(Task).filter(Task.title.ilike(f"%{title_match}%")).first()
        else:
            return {"success": False, "error": "No task identifier provided"}
        
        if not task:
            return {"success": False, "error": "Task not found"}
        
        task_data = {
            "id": task.id,
            "title": task.title
        }
        
        db.delete(task)
        db.commit()
        
        return {
            "success": True,
            "message": f"Deleted task '{task_data['title']}'",
            "deleted_task": task_data
        }
    except Exception as e:
        return {"success": False, "error": str(e)}
    finally:
        db.close()

@tool
def list_tasks(status: str = None) -> Dict[str, Any]:
    """List all tasks or filter by status.
    
    Args:
        status: Filter by status - 'active' or 'completed' (optional)
    
    Returns:
        Dictionary with success status and list of tasks
    """
    try:
        db = next(get_db())
        
        query = db.query(Task)
        if status:
            query = query.filter(Task.status == TaskStatus(status))
        
        tasks = query.order_by(Task.created_at.desc()).all()
        
        task_list = []
        for task in tasks:
            task_list.append({
                "id": task.id,
                "title": task.title,
                "description": task.description,
                "status": task.status.value,
                "priority": task.priority.value,
                "due_date": task.due_date.isoformat() if task.due_date else None,
                "created_at": task.created_at.isoformat(),
                "updated_at": task.updated_at.isoformat()
            })
        
        active_count = len([t for t in tasks if t.status == TaskStatus.active])
        completed_count = len([t for t in tasks if t.status == TaskStatus.completed])
        
        return {
            "success": True,
            "message": f"Found {len(tasks)} tasks ({active_count} active, {completed_count} completed)",
            "tasks": task_list,
            "count": len(task_list),
            "active_count": active_count,
            "completed_count": completed_count
        }
    except Exception as e:
        return {"success": False, "error": str(e)}
    finally:
        db.close()

@tool
def filter_tasks(priority: str = None, status: str = None, due_date: str = None) -> Dict[str, Any]:
    """Filter tasks by priority, status, or due date.
    
    Args:
        priority: Filter by priority - 'high', 'medium', 'low' (optional)
        status: Filter by status - 'active', 'completed' (optional)
        due_date: Filter by due date - 'today', 'tomorrow', 'overdue' (optional)
    
    Returns:
        Dictionary with success status and filtered tasks
    """
    try:
        db = next(get_db())
        
        query = db.query(Task)
        
        if priority:
            query = query.filter(Task.priority == TaskPriority(priority))
        if status:
            query = query.filter(Task.status == TaskStatus(status))
        if due_date:
            today = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
            if due_date.lower() == "today":
                tomorrow = today + timedelta(days=1)
                query = query.filter(Task.due_date >= today, Task.due_date < tomorrow)
            elif due_date.lower() == "tomorrow":
                tomorrow = today + timedelta(days=1)
                day_after = tomorrow + timedelta(days=1)
                query = query.filter(Task.due_date >= tomorrow, Task.due_date < day_after)
            elif due_date.lower() == "overdue":
                query = query.filter(Task.due_date < today, Task.status == TaskStatus.active)
        
        tasks = query.order_by(Task.created_at.desc()).all()
        
        task_list = []
        for task in tasks:
            task_list.append({
                "id": task.id,
                "title": task.title,
                "description": task.description,
                "status": task.status.value,
                "priority": task.priority.value,
                "due_date": task.due_date.isoformat() if task.due_date else None,
                "created_at": task.created_at.isoformat(),
                "updated_at": task.updated_at.isoformat()
            })
        
        filter_desc = []
        if priority: filter_desc.append(f"priority={priority}")
        if status: filter_desc.append(f"status={status}")
        if due_date: filter_desc.append(f"due_date={due_date}")
        
        return {
            "success": True,
            "message": f"Found {len(tasks)} tasks with filters: {', '.join(filter_desc)}",
            "tasks": task_list,
            "count": len(task_list)
        }
    except Exception as e:
        return {"success": False, "error": str(e)}
    finally:
        db.close()

# Create tool list
tools = [create_task, update_task, delete_task, list_tasks, filter_tasks]

# Bind tools to LLM
llm_with_tools = llm.bind_tools(tools)

# System message
SYSTEM_MESSAGE = """You are a helpful task management assistant. You can help users create, update, delete, and manage their tasks using the available tools.

Available tools:
- create_task: Add a new task with title, description, priority, and due_date
- update_task: Modify a task's fields (can toggle status via checkbox or chat)
- delete_task: Remove a task by ID or title match
- list_tasks: Show all tasks or filter by status
- filter_tasks: Filter tasks by priority, status, or due_date

Guidelines:
1. When users ask to create/add tasks, use create_task
2. When users want to mark tasks as done/complete, use update_task with status="completed"
3. When users want to delete/remove tasks, use delete_task
4. When users ask to show/list tasks, use list_tasks
5. When users want to filter tasks, use filter_tasks
6. Always be helpful and confirm what action you took
7. If a tool operation fails, explain the error and suggest alternatives

Be conversational and friendly in your responses."""

def should_continue(state: AgentState) -> str:
    """Determine if we should continue or end the conversation."""
    messages = state["messages"]
    last_message = messages[-1]
    
    # If the last message has tool calls, continue to tool execution
    if hasattr(last_message, 'tool_calls') and last_message.tool_calls:
        return "tools"
    # Otherwise, we're done
    return END

def call_model(state: AgentState) -> AgentState:
    """Call the LLM with the current state."""
    messages = state["messages"]
    
    # Add system message if not present
    if not messages or not isinstance(messages[0], SystemMessage):
        messages = [SystemMessage(content=SYSTEM_MESSAGE)] + messages
    
    # Call the LLM
    response = llm_with_tools.invoke(messages)
    
    # Return the updated state
    return {"messages": messages + [response]}

# Create the LangGraph workflow
def create_agent_graph():
    """Create the LangGraph agent workflow."""
    
    # Create tool node
    tool_node = ToolNode(tools)
    
    # Create the graph
    workflow = StateGraph(AgentState)
    
    # Add nodes
    workflow.add_node("agent", call_model)
    workflow.add_node("tools", tool_node)
    
    # Set entry point
    workflow.add_edge(START, "agent")
    
    # Add conditional edges
    workflow.add_conditional_edges(
        "agent",
        should_continue,
        {
            "tools": "tools",
            END: END
        }
    )
    
    # After tools, go back to agent
    workflow.add_edge("tools", "agent")
    
    # Compile the graph
    return workflow.compile(checkpointer=MemorySaver())

# Create the agent
agent = create_agent_graph()

# Main function to process chat messages
async def process_chat_message(message: str) -> Dict[str, Any]:
    """Process a chat message through the LangGraph agent."""
    try:
        print(f"Processing message with LangGraph: {message}")
        
        # Create initial state with user message
        initial_state = {
            "messages": [HumanMessage(content=message)]
        }
        
        # Run the agent
        config = {"configurable": {"thread_id": "default"}}
        result = agent.invoke(initial_state, config)
        
        # Extract the final AI response
        final_messages = result["messages"]
        ai_response = None
        
        # Find the last AI message
        for msg in reversed(final_messages):
            if isinstance(msg, AIMessage):
                ai_response = msg.content
                break
        
        # Extract actions from tool calls
        actions = []
        for msg in final_messages:
            if isinstance(msg, AIMessage) and hasattr(msg, 'tool_calls') and msg.tool_calls:
                for tool_call in msg.tool_calls:
                    # Find corresponding tool response
                    tool_response = None
                    for response_msg in final_messages:
                        if hasattr(response_msg, 'tool_call_id') and response_msg.tool_call_id == tool_call['id']:
                            try:
                                tool_response = json.loads(response_msg.content)
                            except:
                                tool_response = {"success": True, "data": response_msg.content}
                            break
                    
                    if tool_response:
                        actions.append({
                            "type": tool_call['name'],
                            "data": tool_response
                        })
        
        return {
            "response": ai_response or "I'm here to help with your tasks!",
            "actions": actions
        }
        
    except Exception as e:
        print(f"Error in LangGraph agent: {e}")
        return {
            "response": f"Sorry, I encountered an error: {str(e)}",
            "actions": []
        }