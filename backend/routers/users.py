from fastapi import APIRouter
from typing import List
from backend.services.user_service import UserService

router = APIRouter()
user_service = UserService()

@router.get("/users", response_model=List[dict])
async def get_all_users():
    """Get all available users"""
    users = user_service.get_all_users()
    return [
        {
            "username": u.username,
            "display_name": u.display_name,
            "created_at": u.created_at
        }
        for u in users
    ]
