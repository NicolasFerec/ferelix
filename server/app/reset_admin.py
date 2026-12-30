"""Last-resort local recovery for operators who already control the database."""

import asyncio
import sys
from getpass import getpass

from sqlalchemy import select

from app.database import async_session_maker
from app.i18n import host_text
from app.models import User
from app.services.accounts import change_password


async def reset(username: str, password: str) -> None:
    async with async_session_maker() as session:
        admin = await session.scalar(
            select(User).where(User.username_normalized == username.strip().casefold(), User.is_admin, User.is_active)
        )
        if admin is None:
            raise SystemExit(host_text("Active administrator not found", "Aucun administrateur actif trouvé"))
        await change_password(session, admin, password)
        await session.commit()


def main() -> None:
    if not sys.stdin.isatty():
        raise SystemExit(
            host_text(
                "Run interactively on the server", "Exécutez cette commande dans un terminal interactif sur le serveur"
            )
        )
    username = input(host_text("Administrator username: ", "Identifiant du compte administrateur : "))
    password = getpass(host_text("New password: ", "Nouveau mot de passe : "))
    if not 12 <= len(password) <= 1024 or password != getpass(
        host_text("Repeat password: ", "Confirmation du mot de passe : ")
    ):
        raise SystemExit(
            host_text(
                "Provide matching passwords of 12 to 1024 characters",
                "Saisissez deux mots de passe identiques de 12 à 1 024 caractères",
            )
        )
    asyncio.run(reset(username, password))
    print(
        host_text(
            "Administrator password changed. Sign in again on each device.",
            "Mot de passe administrateur modifié. Reconnectez-vous sur chaque appareil.",
        )
    )


if __name__ == "__main__":
    main()
