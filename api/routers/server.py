from __future__ import annotations

from fastapi import APIRouter
from models import server
import asyncio
from core.server_creation import generate_server
router = APIRouter(prefix="/server", tags=["server"])

@router.post("/create", response_model=server.ServerCreationResponse)
async def create_servers(request: server.ServerCreationRequest):
    servers = []
    tasks = [generate_server(student.student_id) for student in request.students]
    ips = await asyncio.gather(*tasks)

    servers = [
        server.ServerInfo(student_name=student.student_id, ip=ip)
        for student, ip in zip(request.students, ips)
    ]

    print(f"All servers created: {servers}")
    return server.ServerCreationResponse(server_list=servers)
