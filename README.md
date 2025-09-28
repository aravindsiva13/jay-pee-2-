# AI Task Manager Backend

A FastAPI backend with LangGraph AI agent for intelligent task management.

## Features

- 🤖 **AI Agent**: LangGraph + Gemini AI for natural language task management
- 📝 **Task CRUD**: Create, read, update, delete tasks
- 🔄 **Real-time Updates**: WebSocket support for live UI updates
- 🗃️ **Database**: PostgreSQL/SQLite with SQLAlchemy ORM
- 🚀 **FastAPI**: Modern, fast API with automatic docs

## Quick Start

### 1. Setup Environment

```bash
# Clone and navigate to backend
cd backend

# Create virtual environment
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt
```

### 2. Configure Environment Variables

Create a `.env` file:

```bash
# Database (choose one)
DATABASE_URL=sqlite:///./tasks.db  # For local development
# DATABASE_URL=postgresql://username:password@localhost:5432/taskmanager

# Google Gemini API Key (required)
GOOGLE_API_KEY=your_gemini_api_key_here

# API Configuration
API_HOST=0.0.0.0
API_PORT=8000
DEBUG=True

# Frontend URL for CORS
FRONTEND_URL=http://localhost:3000
```

### 3. Get Gemini API Key

1. Go to [Google AI Studio](https://makersuite.google.com/app/apikey)
2. Create a new API key
3. Add it to your `.env` file

### 4. Run the Server

```bash
python main.py
```

The API will be available at:
- **API**: http://localhost:8000
- **Docs**: http://localhost:8000/docs
- **WebSocket**: ws://localhost:8000/ws

## API Endpoints

### Tasks
- `GET /api/tasks` - List all tasks
- `GET /api/tasks/{id}` - Get specific task
- `POST /api/tasks` - Create new task
- `PATCH /api/tasks/{id}` - Update task
- `DELETE /api/tasks/{id}` - Delete task
- `GET /api/tasks/stats` - Get task statistics
- `GET /api/tasks/search?q=query` - Search tasks

### Chat
- `POST /api/chat` - Send message to AI agent
- `WS /ws` - WebSocket for real-time chat

### Development
- `POST /api/dev/seed` - Seed database with sample data
- `GET /api/dev/reset` - Reset database

## AI Agent Capabilities

The LangGraph agent can handle natural language commands like:

### Creating Tasks
- "Add a task to buy groceries tomorrow"
- "Remind me to call John with high priority"
- "Create a task to review documents due next week"

### Managing Tasks
- "Mark the groceries task as done"
- "Complete the review task"
- "Delete the call task"

### Listing Tasks
- "Show me my tasks"
- "What do I need to do today?"
- "List all high priority tasks"

## Architecture

```
├── main.py          # FastAPI app + WebSocket + all endpoints
├── models.py        # SQLAlchemy models + Pydantic schemas
├── database.py      # Database connection and session management
├── agent.py         # LangGraph agent + tools + AI logic
├── requirements.txt # Python dependencies
└── .env            # Environment configuration
```

## Database Schema

```sql
CREATE TABLE tasks (
    id SERIAL PRIMARY KEY,
    title VARCHAR(255) NOT NULL,
    description TEXT DEFAULT '',
    status task_status DEFAULT 'active',
    priority task_priority DEFAULT 'medium',
    due_date TIMESTAMP NULL,
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW()
);
```

## Development

### Running with Hot Reload
```bash
uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

### Testing the Agent
```bash
# Test chat endpoint
curl -X POST "http://localhost:8000/api/chat" \
     -H "Content-Type: application/json" \
     -d '{"message": "Add a task to buy milk tomorrow"}'
```

### Seeding Sample Data
```bash
curl -X POST "http://localhost:8000/api/dev/seed"
```

## WebSocket Usage

Connect to `ws://localhost:8000/ws` and send:

```json
{
  "message": "Create a task to review the proposal"
}
```

Receive responses like:

```json
{
  "type": "chat",
  "payload": {
    "response": "✅ Created task: 'review the proposal' with medium priority",
    "actions": [
      {
        "type": "create",
        "data": {
          "success": true,
          "task": { ... }
        }
      }
    ]
  }
}
```

## Deployment

### Using Docker (Optional)

Create `Dockerfile`:
```dockerfile
FROM python:3.9-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .
EXPOSE 8000

CMD ["python", "main.py"]
```

### Environment Variables for Production
```bash
DATABASE_URL=postgresql://user:pass@localhost:5432/taskmanager
GOOGLE_API_KEY=your_production_api_key
DEBUG=False
FRONTEND_URL=https://your-frontend-domain.com
```

## Troubleshooting

### Common Issues

1. **Import Error**: Make sure all dependencies are installed
   ```bash
   pip install -r requirements.txt
   ```

2. **Database Connection**: Check your DATABASE_URL in `.env`

3. **Gemini API**: Ensure your GOOGLE_API_KEY is valid

4. **CORS Issues**: Update FRONTEND_URL in `.env`

### Logs
The application logs important events. Check console output for debugging.

## Next Steps

- [ ] Add user authentication
- [ ] Implement task categories/tags
- [ ] Add file attachments to tasks
- [ ] Implement recurring tasks
- [ ] Add email notifications
- [ ] Deploy to cloud platform

## Contributing

1. Fork the repository
2. Create a feature branch
3. Make your changes
4. Test thoroughly
5. Submit a pull request