# Ferelix Server

Licensed under the [GNU Affero General Public License v3.0 only](LICENSE).

A self-hosted media server with JWT-based authentication, role-based access control, and HTTP streaming support. Built with FastAPI and designed for personal or family use.

## Features

- 🔐 **Authentication & Authorization**: JWT-based auth with admin/user roles
- 🎬 **Video Streaming**: HTTP Range request support for seeking and partial content delivery
- 📁 **Automatic Library Scanning**: Scheduled folder scanner that discovers video files
- 🗄️ **Database Storage**: SQLite with easy PostgreSQL migration path
- 📊 **Metadata Extraction**: Automatic video metadata extraction using ffprobe (duration, resolution, codec)
- 🔄 **Database Migrations**: Alembic integration for clean schema evolution
- ⚡ **Async Everything**: Built on async/await for high performance
- 🐳 **Docker Support**: Production-ready containerization for easy deployment


## Development

- Python 3.15.3
- [uv](https://docs.astral.sh/uv/)
- ffmpeg (for ffprobe metadata extraction)
- Docker (for production deployment)

Install uv:
```bash
# macOS/Linux
curl -LsSf https://astral.sh/uv/install.sh | sh

# Windows
powershell -c "irm https://astral.sh/uv/install.ps1 | iex"
```

Install ffmpeg:
```bash
# Ubuntu/Debian
sudo apt-get install ffmpeg

# macOS
brew install ffmpeg

# Windows
# Download from https://ffmpeg.org/download.html
```

The repository uses [prek](https://prek.j178.dev/). Install dependencies and [Git hooks](../README.md#git-hooks) from the repository root:

```bash
nvm use
pnpm bootstrap
```
