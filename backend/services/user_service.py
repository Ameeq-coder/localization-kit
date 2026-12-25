import logging
from datetime import datetime
from typing import List

from models import User
from backend.storage.turso_store import TursoStore

logger = logging.getLogger(__name__)

DEFAULT_LOCAL_USERS: tuple[tuple[str, str], ...] = (
    ("ameeq", "Ameeq"),
    ("saad", "Saad"),
    ("hussnain", "Hussnain"),
    ("hammad", "Hammad"),
)
DEFAULT_LOCAL_USERNAME_ORDER = {
    username: index for index, (username, _) in enumerate(DEFAULT_LOCAL_USERS)
}
DEFAULT_LOCAL_USERNAMES = set(DEFAULT_LOCAL_USERNAME_ORDER)


class UserService:
    """Service for managing users"""
    
    def __init__(self, store: TursoStore = None):
        self.store = store or TursoStore()
    
    def get_all_users(self) -> List[User]:
        """Get all users"""
        self.initialize_users()
        users = [
            user for user in self.store.read_users()
            if user.username in DEFAULT_LOCAL_USERNAMES
        ]
        return sorted(users, key=lambda user: DEFAULT_LOCAL_USERNAME_ORDER[user.username])
    
    def initialize_users(self) -> None:
        """Reconcile the local runtime user list to the approved in-house set."""
        existing_users = {
            user.username: user
            for user in self.store.read_users()
        }
        now = datetime.utcnow().isoformat() + 'Z'
        users = [
            User(
                username=username,
                display_name=display_name,
                created_at=existing_users.get(username).created_at if username in existing_users else now,
            )
            for username, display_name in DEFAULT_LOCAL_USERS
        ]

        self.store.write_users(users)
        removed_count = self.store.delete_users_not_in(DEFAULT_LOCAL_USERNAMES)
        logger.info(
            "Initialized %s local users and removed %s non-approved users",
            len(users),
            removed_count,
        )
