.PHONY: setup dev lint typecheck test check format clean help

# Install Python and Node deps
setup:
	@echo "Setting up dependencies..."
	pip install -r requirements.txt
	npm install

# Start docker-compose services
dev:
	@echo "Starting development environment..."
	docker-compose up -d

# Run linting
lint:
	@echo "Running lint checks..."
	ruff check .
	npm run lint

# Run type checking
typecheck:
	@echo "Running type checks..."
	mypy .
	tsc --noEmit

# Run tests
test:
	@echo "Running tests..."
	pytest
	npm run test

# Run all checks (lint + typecheck + test)
check: lint typecheck test

# Format code
format:
	@echo "Formatting code..."
	ruff format .

# Stop docker-compose and clean temp files
clean:
	@echo "Cleaning environment..."
	docker-compose down
	find . -type d -name "__pycache__" -exec rm -rf {} +
	rm -rf dist build .pytest_cache .mypy_cache .ruff_cache

# Show available targets
help:
	@echo "Available targets:"
	@echo "  setup     - Install Python and Node deps"
	@echo "  dev       - Start docker-compose services"
	@echo "  lint      - Run ruff check and eslint"
	@echo "  typecheck - Run mypy and tsc --noEmit"
	@echo "  test      - Run pytest and vitest"
	@echo "  check     - lint + typecheck + test (all checks)"
	@echo "  format    - Run ruff format"
	@echo "  clean     - Stop docker-compose and clean temp files"
	@echo "  help      - Show this help message"
