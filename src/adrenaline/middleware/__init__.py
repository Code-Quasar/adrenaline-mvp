"""Middleware: the chain the kernel runs around every feature call.

Each sub-folder is one step, placed by `order` in its manifest. Features never
import these; the kernel applies them.
"""
