from django.urls import include, path
from rest_framework.routers import DefaultRouter

from memory.api.v1.views.events import StoreEventsView
from memory.api.v1.views.files import FileIngestView
from memory.api.v1.views.memories import MemoryViewSet
from memory.api.v1.views.retrieve import RetrieveMemoryView

router = DefaultRouter()
router.register("memories", MemoryViewSet, basename="memory")

urlpatterns = [
    path("memory/retrieve", RetrieveMemoryView.as_view(), name="memory-retrieve"),
    path("memory/events", StoreEventsView.as_view(), name="memory-events"),
    path("memory/files", FileIngestView.as_view(), name="memory-files"),
    path("", include(router.urls)),
]
