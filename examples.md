# FastAPI Pattern Examples

## Router

```python
router = APIRouter(prefix='/users', tags=['users'])

@router.get('/{user_id}', response_model=BaseResponse[UserOut])
async def get_user(
    user_id: str,
    service: UserService = Depends(get_user_service),
    _: UserOut = Depends(get_current_user),
) -> BaseResponse[UserOut]:
    user = await service.find_by_id(user_id)
    return BaseResponse(data=user)

@router.post('/', response_model=BaseResponse[UserOut], status_code=201)
async def create_user(
    payload: UserCreate,
    service: UserService = Depends(get_user_service),
) -> BaseResponse[UserOut]:
    user = await service.create(payload)
    return BaseResponse(data=user)
```

## Schema from ORM model

```python
class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    email: str
```

## Domain service

```python
class UserService:
    def __init__(self, repo: UserRepository, cache: RedisService):
        self.repo = repo
        self.cache = cache

    async def find_by_id(self, user_id: str) -> UserOut:
        cached = await self.cache.get(f'user:{user_id}')
        if cached is not None:
            return UserOut.model_validate(cached)

        user = await self.repo.find_by_id(user_id)
        if user is None:
            raise AppError(code='USER_NOT_FOUND', message='User not found', status_code=404)

        result = UserOut.model_validate(user)
        await self.cache.set(f'user:{user_id}', result.model_dump(), ttl=300)
        return result
```

## Repository

```python
class UserRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def find_by_id(self, user_id: str) -> User | None:
        stmt = select(User).where(User.id == user_id)
        return await self.session.scalar(stmt)

    async def find_by_email(self, email: str) -> User | None:
        stmt = select(User).where(User.email == email)
        return await self.session.scalar(stmt)

    async def create(self, data: dict[str, Any]) -> User:
        user = User(**data)
        self.session.add(user)
        await self.session.flush()
        await self.session.refresh(user)
        return user
```

## Dependencies

```python
async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
    session: AsyncSession = Depends(get_session),
) -> UserOut:
    return await auth_from_token(credentials.credentials, session)


def get_redis_service() -> RedisService:
    return RedisService(redis_client)


def get_user_service(
    session: AsyncSession = Depends(get_session),
    cache: RedisService = Depends(get_redis_service),
) -> UserService:
    return UserService(repo=UserRepository(session), cache=cache)
```

## Auth service

Access and refresh tokens must use distinct token type claims and expirations. Refresh tokens should support rotation/revocation or equivalent server-side session control.

```python
class AuthService:
    def __init__(self, repo: UserRepository):
        self.repo = repo

    async def login(self, email: str, password: str) -> TokenPair:
        user = await self.repo.find_by_email(email)
        if user is None or not verify_password(password, user.hashed_password):
            raise AppError(code='INVALID_CREDENTIALS', message='Invalid credentials', status_code=401)

        return TokenPair(
            access_token=create_access_token(str(user.id)),
            refresh_token=create_refresh_token(str(user.id)),
        )
```

## Redis service

```python
class RedisService:
    def __init__(self, client: Redis):
        self.client = client

    async def get(self, key: str) -> Any | None:
        raw = await self.client.get(key)
        return None if raw is None else json.loads(raw)

    async def set(self, key: str, value: Any, ttl: int = 300) -> None:
        await self.client.set(key, json.dumps(value), ex=ttl)

    async def delete(self, key: str) -> None:
        await self.client.delete(key)

    async def exists(self, key: str) -> bool:
        return bool(await self.client.exists(key))
```

## Endpoint test

```python
@pytest.mark.asyncio
async def test_get_user_returns_user(client: AsyncClient, auth_headers: dict[str, str]):
    response = await client.get('/api/v1/users/user_123', headers=auth_headers)

    assert response.status_code == 200
    assert response.json() == {
        'success': True,
        'data': {
            'id': 'user_123',
            'email': 'user@example.com',
        },
    }
```
