from fastapi import APIRouter, Depends, HTTPException

from app.schemas.task_plan import (
    AnalyzeTaskRequest,
    AnalyzeTaskResponse,
    CompilerUsageSummary,
)
from app.services.task_compiler import (
    TaskCompilationError,
    TaskCompilerService,
    get_task_compiler,
)

router = APIRouter(prefix="/api", tags=["task-compiler"])


@router.post("/analyze-task", response_model=AnalyzeTaskResponse)
async def analyze_task(
    request: AnalyzeTaskRequest,
    compiler: TaskCompilerService = Depends(get_task_compiler),
) -> AnalyzeTaskResponse:
    """Analyze a natural-language coding task using Gemini and return a validated Task Execution Plan."""
    try:
        result = await compiler.analyze_task(task=request.task, context=request.context)
    except TaskCompilationError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={
                "error": exc.message,
                "details": exc.details,
            },
        ) from exc

    return AnalyzeTaskResponse(
        success=True,
        task_plan=result.task_plan,
        compiler_model=result.compiler_model,
        compiler_usage=CompilerUsageSummary(
            input_tokens=result.usage.input_tokens,
            output_tokens=result.usage.output_tokens,
            total_tokens=result.usage.total_tokens,
        ),
        latency_ms=result.latency_ms,
    )
