"""Resolve project-owned APKs for a recording or one execution."""


class BuildUnavailable(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


BUILD_FIELDS = ("build_id", "build_hash", "build_package", "build_version_name",
                 "build_version_code", "build_signer_sha256")


def resolve_build_pin(connection, project_id, settings, selected=None):
    original = settings.get("build_id")
    build_id = selected or original
    if not build_id:
        return {}
    row = connection.execute("""
        SELECT b.content_hash,b.package_name,b.version_name,i.version_code,i.signer_sha256
        FROM app_builds b LEFT JOIN app_build_identities i
          ON i.project_id=b.project_id AND i.build_id=b.build_id
        WHERE b.project_id=? AND b.build_id=? AND b.ready=1 AND b.object_key IS NOT NULL
    """, (str(project_id), str(build_id))).fetchone()
    if not row:
        raise BuildUnavailable("BUILD_MISSING", "프로젝트에 설치 가능한 빌드가 없습니다.")
    if settings.get("target_kind") != "android" or not row[1] or row[1] != settings.get("android_package"):
        raise BuildUnavailable("BUILD_TARGET_MISMATCH", "선택한 APK와 케이스의 대상 앱이 다릅니다.")
    if not row[3] or not row[4]:
        raise BuildUnavailable("BUILD_UNVERIFIED", "빌드 번호와 서명 확인을 위해 APK를 다시 등록하세요.")
    if original and selected and selected != original:
        prior = connection.execute(
            "SELECT signer_sha256 FROM app_build_identities WHERE project_id=? AND build_id=?",
            (str(project_id), str(original))).fetchone()
        if not prior or not prior[0] or prior[0] != row[4]:
            raise BuildUnavailable("BUILD_SIGNER_MISMATCH", "기존 APK와 같은 서명인지 확인할 수 없습니다.")
    return dict(zip(BUILD_FIELDS, (str(build_id), *(str(v or "") for v in row)), strict=True))
