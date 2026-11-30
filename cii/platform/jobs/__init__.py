"""Background job framework (F §3 ``JobQueue``; G §11; E §3.2).

``queue`` holds the port and its two implementations (in memory, PostgreSQL); ``worker`` holds
the generic loop that leases a job, runs its handler and records the outcome. Job handlers
themselves compose domain modules and therefore live in ``cii.app_services.jobs`` (F §1).
"""
