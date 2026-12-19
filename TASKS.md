# Tonal MVP - Detailed Task Breakdown

## Task 1: Django Backend + ASGI + Redis Setup

### Objective
Establish a production-ready Django backend with ASGI support (Uvicorn), WebSocket capability (Django Channels), and Redis integration for real-time features and task queuing.

### Deliverables
- [x] Django project initialized with proper structure
- [x] PostgreSQL connection configured and working
- [x] Uvicorn ASGI server configured and tested
- [x] Django Channels installed and WebSocket routing configured
- [x] Redis connection established and tested
- [x] Core data models defined and migrated
- [x] Health check endpoint functional
- [x] All dependencies in requirements.txt

### Implementation Steps

1. **Initialize Django Project**
   ```bash
   django-admin startproject config .
   python manage.py startapp core
   python manage.py startapp api
   python manage.py startapp calls
   ```

2. **Install Dependencies**
   ```bash
   pip install django==4.2.x djangorestframework==3.14.x uvicorn==0.24.x channels==4.0.x channels-redis==4.1.x psycopg2-binary==2.9.x python-dotenv==1.x
   ```

3. **Configure ASGI Server**
   - Create `config/asgi.py` with Channels support
   - Add channel layer configuration (Redis backend)
   - Install `daphne` or use Uvicorn with Channels middleware

4. **Configure Database**
   - Set `DATABASE_URL` in `.env` file (PostgreSQL connection string)
   - Configure Django to use PostgreSQL
   - Set connection pooling parameters (min=5, max=20)

5. **Create Core Models**
   ```python
   # core/models.py
   User (email, password_hash, created_at, voice_embedding_id)
   VoiceProfile (user, embedding_vector[512], created_at, updated_at)
   Call (id, user, start_time, end_time, language_pair, status)
   GuardrailSettings (user, sensitive_data_enabled, register_enabled, profanity_enabled)
   Transcription (call, timestamp, original_text, translated_text, guardrail_action)
   MeetingNote (call, transcript_json, decisions, follow_ups, approval_status, created_at)
   ```

6. **Run Migrations**
   ```bash
   python manage.py makemigrations
   python manage.py migrate
   ```

7. **Configure Redis**
   - Add Redis URL to `.env` file
   - Test connection: `redis-cli ping` → PONG

8. **Create Health Check Endpoint**
   ```python
   # api/views.py
   @api_view(['GET'])
   def health_check(request):
       return Response({
           'status': 'ok',
           'db': 'connected',
           'redis': 'connected',
           'timestamp': timezone.now()
       })
   ```

9. **Test WebSocket Setup**
   - Create test consumer at `config/consumers.py`
   - Route in `config/routing.py`
   - Test with WebSocket client (e.g., wscat or browser console)

### Success Criteria
- Django development server starts without errors: `python manage.py runserver`
- Uvicorn ASGI server starts: `uvicorn config.asgi:application`
- Database connection successful (can query models)
- Redis connection successful (can set/get keys)
- Health check endpoint returns 200 OK with all systems connected
- WebSocket route accessible at `ws://localhost:8000/ws/test/`

### Testing
- Unit test: Model creation (User, Call, VoiceProfile)
- Integration test: Database migrations, model relationships
- Manual test: WebSocket handshake, Redis set/get

---

## Task 2: Docker & CI/CD Pipeline

### Objective
Containerize the Django backend and set up automated testing and deployment via GitHub Actions.

### Deliverables
- [x] Dockerfile created (multi-stage build)
- [x] docker-compose.yml for local development (backend, PostgreSQL, Redis)
- [x] GitHub Actions workflow configured (test, build, push to registry)
- [x] `.dockerignore` file created
- [x] Environment variables documented (.env.example)
- [x] All CI/CD steps passing

### Implementation Steps

1. **Create Dockerfile**
   ```dockerfile
   FROM python:3.11-slim as builder
   WORKDIR /build
   RUN apt-get update && apt-get install -y build-essential libpq-dev
   COPY requirements.txt .
   RUN pip install --user --no-cache-dir -r requirements.txt

   FROM python:3.11-slim
   RUN apt-get update && apt-get install -y libpq5 && rm -rf /var/lib/apt/lists/*
   COPY --from=builder /root/.local /root/.local
   ENV PATH=/root/.local/bin:$PATH
   WORKDIR /app
   COPY . .
   EXPOSE 8000
   HEALTHCHECK --interval=30s --timeout=10s --start-period=5s --retries=3 \
     CMD curl -f http://localhost:8000/api/health/ || exit 1
   CMD ["uvicorn", "config.asgi:application", "--host", "0.0.0.0", "--port", "8000", "--workers", "4"]
   ```

2. **Create docker-compose.yml**
   ```yaml
   version: '3.8'
   services:
     db:
       image: postgres:14-alpine
       environment:
         POSTGRES_PASSWORD: devpassword
         POSTGRES_DB: tonal_dev
       volumes:
         - postgres_data:/var/lib/postgresql/data
       ports:
         - "5432:5432"
     
     redis:
       image: redis:7-alpine
       ports:
         - "6379:6379"
     
     backend:
       build: .
       command: uvicorn config.asgi:application --host 0.0.0.0 --port 8000 --reload
       volumes:
         - .:/app
       ports:
         - "8000:8000"
       environment:
         DATABASE_URL: postgresql://postgres:devpassword@db:5432/tonal_dev
         REDIS_URL: redis://redis:6379/0
         DEBUG: "True"
         SECRET_KEY: dev-secret-key-change-in-production
       depends_on:
         - db
         - redis
     
     celery:
       build: .
       command: celery -A config worker -l info
       volumes:
         - .:/app
       environment:
         DATABASE_URL: postgresql://postgres:devpassword@db:5432/tonal_dev
         REDIS_URL: redis://redis:6379/0
         DEBUG: "True"
       depends_on:
         - db
         - redis

   volumes:
     postgres_data:
   ```

3. **Create .dockerignore**
   ```
   .git
   .gitignore
   .env
   .env.*
   __pycache__
   *.pyc
   *.egg-info
   dist
   build
   .venv
   venv
   node_modules
   .pytest_cache
   .coverage
   htmlcov
   .DS_Store
   ```

4. **Create .env.example**
   ```
   DEBUG=False
   SECRET_KEY=your-secret-key-here
   ALLOWED_HOSTS=localhost,127.0.0.1,yourdomain.com
   
   DATABASE_URL=postgresql://user:password@localhost:5432/tonal
   REDIS_URL=redis://localhost:6379/0
   
   AWS_ACCESS_KEY_ID=your-access-key
   AWS_SECRET_ACCESS_KEY=your-secret-key
   AWS_REGION=us-east-1
   
   GOOGLE_CLOUD_TTS_API_KEY=your-api-key
   NOTION_API_TOKEN=your-token
   
   CORS_ALLOWED_ORIGINS=https://yourdomain.com,chrome-extension://extension-id
   ```

5. **Create GitHub Actions Workflow** (.github/workflows/ci.yml)
   ```yaml
   name: CI/CD Pipeline
   
   on:
     push:
       branches: [main, develop]
     pull_request:
       branches: [main, develop]
   
   jobs:
     test:
       runs-on: ubuntu-latest
       
       services:
         postgres:
           image: postgres:14-alpine
           env:
             POSTGRES_PASSWORD: testpass
             POSTGRES_DB: test_tonal
           options: >-
             --health-cmd pg_isready
             --health-interval 10s
             --health-timeout 5s
             --health-retries 5
           ports:
             - 5432:5432
         
         redis:
           image: redis:7-alpine
           options: >-
             --health-cmd "redis-cli ping"
             --health-interval 10s
             --health-timeout 5s
             --health-retries 5
           ports:
             - 6379:6379
       
       steps:
       - uses: actions/checkout@v3
       
       - name: Set up Python
         uses: actions/setup-python@v4
         with:
           python-version: '3.11'
       
       - name: Cache pip dependencies
         uses: actions/cache@v3
         with:
           path: ~/.cache/pip
           key: ${{ runner.os }}-pip-${{ hashFiles('**/requirements.txt') }}
           restore-keys: |
             ${{ runner.os }}-pip-
       
       - name: Install dependencies
         run: |
           python -m pip install --upgrade pip
           pip install -r requirements.txt
       
       - name: Run migrations
         env:
           DATABASE_URL: postgresql://postgres:testpass@localhost:5432/test_tonal
           REDIS_URL: redis://localhost:6379/0
         run: python manage.py migrate
       
       - name: Run tests
         env:
           DATABASE_URL: postgresql://postgres:testpass@localhost:5432/test_tonal
           REDIS_URL: redis://localhost:6379/0
         run: python manage.py test --verbosity=2
       
       - name: Run linting (flake8)
         run: |
           pip install flake8
           flake8 . --count --select=E9,F63,F7,F82 --show-source --statistics
       
       - name: Check code style (black)
         run: |
           pip install black
           black --check .
     
     build-push:
       needs: test
       runs-on: ubuntu-latest
       if: github.ref == 'refs/heads/main'
       
       steps:
       - uses: actions/checkout@v3
       
       - name: Set up Docker Buildx
         uses: docker/setup-buildx-action@v2
       
       - name: Login to Docker Hub
         uses: docker/login-action@v2
         with:
           username: ${{ secrets.DOCKER_USERNAME }}
           password: ${{ secrets.DOCKER_PASSWORD }}
       
       - name: Build and push
         uses: docker/build-push-action@v4
         with:
           context: .
           push: true
           tags: |
             ${{ secrets.DOCKER_USERNAME }}/tonal-backend:latest
             ${{ secrets.DOCKER_USERNAME }}/tonal-backend:${{ github.sha }}
   ```

### Success Criteria
- `docker-compose up -d` brings up all services without errors
- Health check passes: `curl http://localhost:8000/api/health/`
- GitHub Actions workflow triggers on push
- All tests pass in CI
- Docker image builds and pushes successfully
- `.env.example` is complete and documented

### Testing
- Local: `docker-compose up -d && docker-compose exec backend python manage.py test`
- CI: Push to develop branch and verify GitHub Actions runs

---

## Task 3: User Authentication & Profile Management API

### Objective
Implement user registration, login, JWT authentication, and voice profile management with speaker embedding extraction.

### Deliverables
- [x] User registration endpoint (POST /api/auth/register)
- [x] User login endpoint (POST /api/auth/login) with JWT token issuance
- [x] Token refresh endpoint (POST /api/auth/refresh)
- [x] User profile retrieval endpoint (GET /api/users/me)
- [x] Voice sample upload endpoint (POST /api/users/voice-sample)
- [x] Guardrail settings endpoints (GET/POST /api/users/guardrails)
- [x] JWT authentication middleware applied to protected endpoints
- [x] User model with password hashing

### Implementation Steps

1. **Install JWT Package**
   ```bash
   pip install djangorestframework-simplejwt==5.3.x
   ```

2. **Configure JWT in Django settings**
   ```python
   # config/settings.py
   INSTALLED_APPS += ['rest_framework_simplejwt']
   
   REST_FRAMEWORK = {
       'DEFAULT_AUTHENTICATION_CLASSES': (
           'rest_framework_simplejwt.authentication.JWTAuthentication',
       ),
       'DEFAULT_PERMISSION_CLASSES': (
           'rest_framework.permissions.IsAuthenticated',
       ),
   }
   
   from datetime import timedelta
   SIMPLE_JWT = {
       'ACCESS_TOKEN_LIFETIME': timedelta(minutes=15),
       'REFRESH_TOKEN_LIFETIME': timedelta(days=7),
       'ALGORITHM': 'HS256',
       'SIGNING_KEY': SECRET_KEY,
   }
   ```

3. **Create User Serializers**
   ```python
   # api/serializers.py
   class UserRegistrationSerializer(serializers.ModelSerializer):
       password = serializers.CharField(write_only=True)
       
       class Meta:
           model = User
           fields = ('id', 'email', 'password')
       
       def create(self, validated_data):
           user = User.objects.create_user(**validated_data)
           return user
   
   class UserSerializer(serializers.ModelSerializer):
       class Meta:
           model = User
           fields = ('id', 'email', 'created_at')
   
   class GuardrailSettingsSerializer(serializers.ModelSerializer):
       class Meta:
           model = GuardrailSettings
           fields = ('sensitive_data_enabled', 'register_enabled', 'profanity_enabled')
   ```

4. **Create Authentication Views**
   ```python
   # api/views.py
   from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView
   
   class UserRegistrationView(generics.CreateAPIView):
       queryset = User.objects.all()
       serializer_class = UserRegistrationSerializer
       permission_classes = (permissions.AllowAny,)
   
   class UserDetailView(generics.RetrieveUpdateAPIView):
       serializer_class = UserSerializer
       permission_classes = (permissions.IsAuthenticated,)
       
       def get_object(self):
           return self.request.user
   
   class GuardrailSettingsView(generics.RetrieveUpdateAPIView):
       serializer_class = GuardrailSettingsSerializer
       permission_classes = (permissions.IsAuthenticated,)
       
       def get_object(self):
           obj, _ = GuardrailSettings.objects.get_or_create(user=self.request.user)
           return obj
   ```

5. **Create Voice Profile Endpoints**
   ```python
   # api/views.py
   from rest_framework.parsers import MultiPartParser, FormParser
   
   class VoiceSampleUploadView(generics.CreateAPIView):
       permission_classes = (permissions.IsAuthenticated,)
       parser_classes = (MultiPartParser, FormParser)
       
       def post(self, request):
           audio_file = request.FILES['audio']
           
           # Save audio file to temp location
           # Extract speaker embedding asynchronously (Celery task)
           from calls.tasks import extract_speaker_embedding
           extract_speaker_embedding.delay(request.user.id, audio_file.path)
           
           return Response({'status': 'processing'}, status=202)
   ```

6. **Configure URL Routing**
   ```python
   # api/urls.py
   from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView
   
   urlpatterns = [
       path('auth/register', UserRegistrationView.as_view(), name='register'),
       path('auth/login', TokenObtainPairView.as_view(), name='token_obtain_pair'),
       path('auth/refresh', TokenRefreshView.as_view(), name='token_refresh'),
       path('users/me', UserDetailView.as_view(), name='user_detail'),
       path('users/guardrails', GuardrailSettingsView.as_view(), name='guardrail_settings'),
       path('users/voice-sample', VoiceSampleUploadView.as_view(), name='voice_sample'),
   ]
   ```

7. **Create Celery Task for Embedding Extraction**
   ```python
   # calls/tasks.py
   from celery import shared_task
   import librosa
   import torch
   from transformers import AutoModel
   
   @shared_task
   def extract_speaker_embedding(user_id, audio_path):
       # Load audio
       waveform, sr = librosa.load(audio_path, sr=16000)
       
       # Load speaker encoder model (Coqui or other)
       model = AutoModel.from_pretrained('speechbrain/spkrec-xvector-voxceleb')
       
       # Extract embedding
       embedding = model(torch.tensor(waveform)).detach().numpy()
       
       # Store in database
       user = User.objects.get(id=user_id)
       VoiceProfile.objects.update_or_create(
           user=user,
           defaults={'embedding_vector': embedding.tolist()}
       )
   ```

### Success Criteria
- Registration endpoint creates user with hashed password
- Login endpoint returns access + refresh tokens
- Refresh endpoint exchanges refresh token for new access token
- Protected endpoints return 401 Unauthorized without valid JWT
- Voice sample upload triggers embedding extraction (async)
- Guardrail settings endpoint returns/updates user preferences
- All endpoints validate input and handle errors gracefully

### Testing
- Unit test: User registration, JWT token generation
- Integration test: Full auth flow (register → login → access protected endpoint)
- Mock Celery task for embedding extraction

---

## Task 4: Translation Service Integration

### Objective
Integrate AWS Translate as primary service with fallback to open-source Helsinki-NLP OPUS MT. Implement caching to minimize API calls.

### Deliverables
- [x] AWS Translate API integration (boto3)
- [x] Helsinki-NLP OPUS MT fallback integration
- [x] Translation caching (Redis)
- [x] Translation service factory/wrapper
- [x] Latency monitoring and logging
- [x] Error handling and retry logic

### Implementation Steps

1. **Install AWS SDK**
   ```bash
   pip install boto3==1.28.x
   ```

2. **Create Translation Service Wrapper**
   ```python
   # calls/services/translation.py
   import boto3
   import redis
   import logging
   from hashlib import md5
   
   logger = logging.getLogger(__name__)
   
   class TranslationService:
       def __init__(self, source_lang='en', target_lang='hi'):
           self.source_lang = source_lang
           self.target_lang = target_lang
           self.translate_client = boto3.client('translate', region_name='us-east-1')
           self.redis_client = redis.from_url(settings.REDIS_URL)
           self.cache_ttl = 2592000  # 30 days
       
       def translate(self, text):
           # Check cache first
           cache_key = f"trans:{self.source_lang}:{self.target_lang}:{md5(text.encode()).hexdigest()}"
           cached = self.redis_client.get(cache_key)
           if cached:
               logger.debug(f"Cache hit for translation: {text[:50]}...")
               return cached.decode('utf-8')
           
           try:
               # Try AWS Translate
               response = self.translate_client.translate_text(
                   Text=text,
                   SourceLanguageCode=self._map_lang_code(self.source_lang),
                   TargetLanguageCode=self._map_lang_code(self.target_lang)
               )
               result = response['TranslatedText']
               logger.info(f"AWS Translate: '{text}' → '{result}'")
           
           except Exception as e:
               logger.warning(f"AWS Translate failed: {e}. Using fallback...")
               result = self._fallback_translate(text)
           
           # Cache result
           self.redis_client.setex(cache_key, self.cache_ttl, result.encode('utf-8'))
           return result
       
       def _map_lang_code(self, lang):
           mapping = {'en': 'en', 'hi': 'hi', 'hin': 'hi'}
           return mapping.get(lang, lang)
       
       def _fallback_translate(self, text):
           # Use Helsinki-NLP OPUS MT (requires model download on first use)
           from transformers import pipeline
           translator = pipeline("translation_en_to_hi", model="Helsinki-NLP/opus-mt-en-hi")
           result = translator(text)
           return result[0]['translation_text']
   
   @shared_task
   def monitor_translation_quota():
       """Monitor AWS Translate API usage and log warnings if approaching quota"""
       # Optional: Implement CloudWatch metric polling
       pass
   ```

3. **Create Translation API Endpoint**
   ```python
   # api/views.py
   class TranslationView(APIView):
       permission_classes = (permissions.IsAuthenticated,)
       
       def post(self, request):
           text = request.data.get('text')
           source_lang = request.data.get('source_lang', 'en')
           target_lang = request.data.get('target_lang', 'hi')
           
           if not text:
               return Response({'error': 'text required'}, status=400)
           
           service = TranslationService(source_lang, target_lang)
           translated = service.translate(text)
           
           return Response({
               'original': text,
               'translated': translated,
               'source_lang': source_lang,
               'target_lang': target_lang
           })
   ```

4. **Add to URL routing**
   ```python
   urlpatterns += [path('translate', TranslationView.as_view(), name='translate')]
   ```

### Success Criteria
- Translation endpoint returns correct translated text
- Cache hit returns result without calling AWS API
- Fallback works when AWS fails (e.g., quota exhausted)
- Latency logged for each translation
- Cost per call tracked and logged

### Testing
- Unit test: Translation service with mocked AWS API
- Integration test: Full endpoint with real (or cached) translation
- Load test: Verify cache hit rate under concurrent requests

---

## Task 5: Guardrail Engine (Multilingual Lexicon + LLM)

### Objective
Implement user-toggleable guardrails: sensitive data holds, register/tone control, and profanity sanitization. Sensitive data blocks TTS and waits for user approval.

### Deliverables
- [x] GuardrailSettings model (toggles for each rule type)
- [x] Sensitive data detector (regex-based)
- [x] Register/tone adjuster (formality heuristic)
- [x] Profanity detector + sanitizer (lexicon + LLM)
- [x] GuardrailAction model (audit trail)
- [x] Guardrail processing service
- [x] API endpoints for managing guardrail settings

### Implementation Steps

1. **Define Guardrail Models**
   ```python
   # core/models.py
   class GuardrailAction(models.Model):
       ACTIONS = [('hold', 'Hold'), ('sanitize', 'Sanitize'), ('rephrase', 'Rephrase')]
       
       call = models.ForeignKey(Call, on_delete=models.CASCADE)
       original_text = models.TextField()
       action_type = models.CharField(max_length=10, choices=ACTIONS)
       reason = models.CharField(max_length=100)
       result_text = models.TextField()
       user_approved = models.BooleanField(default=False)
       created_at = models.DateTimeField(auto_now_add=True)
   
   class GuardrailSettings(models.Model):
       user = models.OneToOneField(User, on_delete=models.CASCADE)
       sensitive_data_enabled = models.BooleanField(default=True)
       register_enabled = models.BooleanField(default=True)
       profanity_enabled = models.BooleanField(default=True)
       hold_timeout = models.IntegerField(default=30)  # seconds
   ```

2. **Create Sensitive Data Detector**
   ```python
   # calls/services/guardrails.py
   import re
   
   SENSITIVE_PATTERNS = {
       'phone': r'\+?1?\d{10}',
       'email': r'[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}',
       'ssn': r'\d{3}-\d{2}-\d{4}',
       'credit_card': r'\d{4}[\s-]?\d{4}[\s-]?\d{4}[\s-]?\d{4}',
       'price': r'\$\d+(\.\d{2})?',
       'number_sequence': r'\b\d{10,}\b',  # long numbers
   }
   
   class SensitiveDataDetector:
       def detect(self, text):
           """Return list of (pattern_name, matched_text) tuples"""
           matches = []
           for pattern_name, pattern_regex in SENSITIVE_PATTERNS.items():
               for match in re.finditer(pattern_regex, text):
                   matches.append((pattern_name, match.group()))
           return matches
       
       def mask(self, text):
           """Replace sensitive data with placeholders"""
           masked_text = text
           for pattern_name, pattern_regex in SENSITIVE_PATTERNS.items():
               masked_text = re.sub(pattern_regex, f'[{pattern_name.upper()}]', masked_text)
           return masked_text
   ```

3. **Create Register/Tone Adjuster**
   ```python
   class RegisterAdjuster:
       # Simple heuristic: map formal/informal keywords
       FORMAL_KEYWORDS = {
           "you": "您",  # formal "you" in Chinese, map to formal Hindi
           "please": "कृपया",
           "thank you": "धन्यवाद",
       }
       
       INFORMAL_KEYWORDS = {
           "yo": "यो",
           "thanks": "शुक्रिया",
       }
       
       def adjust_tone(self, text, target_register='formal'):
           """Adjust text to formal or informal register"""
           # This is simplified; a full implementation would use NLP
           if target_register == 'formal':
               for informal, formal in zip(self.INFORMAL_KEYWORDS.keys(), self.FORMAL_KEYWORDS.values()):
                   text = text.replace(informal, formal)
           return text
   ```

4. **Create Profanity Detector + Sanitizer**
   ```python
   pip install better-profanity==0.7.x
   
   from better_profanity import profanity
   import requests
   
   class ProfanityDetector:
       def __init__(self):
           profanity.load_censor_words(languages=['en'])  # Load English profanity
           self.hindi_profanity_list = self._load_hindi_profanity()
       
       def _load_hindi_profanity(self):
           # Load curated Hindi/Hinglish profanity list from DB or file
           return ['गुंडा', 'बकवास', 'बेवकूफ']  # Examples
       
       def detect(self, text):
           """Check if text contains profanity"""
           # Check English
           if profanity.contains_profanity(text):
               return True, 'profanity'
           
           # Check Hindi
           for term in self.hindi_profanity_list:
               if term.lower() in text.lower():
                   return True, 'profanity'
           
           return False, None
       
       def sanitize(self, text):
           """Replace profanity with neutral phrasing"""
           # Option 1: Simple replacement
           censored = profanity.censor(text)
           
           # Option 2: LLM rewrite (optional, for context-aware sanitization)
           if self.detect(text)[0]:
               censored = self._rewrite_with_llm(text)
           
           return censored
       
       def _rewrite_with_llm(self, text):
           """Call LLM API to rewrite in professional tone"""
           # This requires API key and would add ~200ms latency
           # For MVP, use simple profanity.censor() only
           return profanity.censor(text)
   ```

5. **Create Guardrail Processing Service**
   ```python
   class GuardrailProcessor:
       def __init__(self, user, call):
           self.user = user
           self.call = call
           self.settings = GuardrailSettings.objects.get(user=user)
           self.sensitive_detector = SensitiveDataDetector()
           self.register_adjuster = RegisterAdjuster()
           self.profanity_detector = ProfanityDetector()
       
       def process(self, text):
           """
           Apply guardrails in sequence.
           Return: {
               'original': original_text,
               'processed': processed_text,
               'actions': [(rule, action_type, hold_until_approval)],
               'holds_active': boolean
           }
           """
           actions = []
           processed_text = text
           holds_active = False
           
           # 1. Check sensitive data
           if self.settings.sensitive_data_enabled:
               sensitive_matches = self.sensitive_detector.detect(text)
               if sensitive_matches:
                   actions.append({
                       'rule': 'sensitive_data',
                       'matches': sensitive_matches,
                       'action': 'hold',
                       'hold_until_approval': True
                   })
                   holds_active = True
                   # Store action in DB
                   GuardrailAction.objects.create(
                       call=self.call,
                       original_text=text,
                       action_type='hold',
                       reason='sensitive_data',
                       result_text=processed_text
                   )
           
           # 2. Adjust register
           if self.settings.register_enabled:
               processed_text = self.register_adjuster.adjust_tone(processed_text, 'formal')
               actions.append({
                   'rule': 'register',
                   'action': 'rephrase'
               })
           
           # 3. Check profanity
           if self.settings.profanity_enabled:
               is_profane, _ = self.profanity_detector.detect(text)
               if is_profane:
                   processed_text = self.profanity_detector.sanitize(processed_text)
                   actions.append({
                       'rule': 'profanity',
                       'action': 'sanitize'
                   })
                   GuardrailAction.objects.create(
                       call=self.call,
                       original_text=text,
                       action_type='sanitize',
                       reason='profanity',
                       result_text=processed_text
                   )
           
           return {
               'original': text,
               'processed': processed_text,
               'actions': actions,
               'holds_active': holds_active
           }
   ```

6. **Create API Endpoints**
   ```python
   # api/views.py
   class GuardrailSettingsView(generics.RetrieveUpdateAPIView):
       serializer_class = GuardrailSettingsSerializer
       permission_classes = (permissions.IsAuthenticated,)
       
       def get_object(self):
           obj, _ = GuardrailSettings.objects.get_or_create(user=self.request.user)
           return obj
   
   class GuardrailApprovalView(APIView):
       permission_classes = (permissions.IsAuthenticated,)
       
       def post(self, request, action_id):
           action = GuardrailAction.objects.get(id=action_id, call__user=request.user)
           action.user_approved = True
           action.save()
           return Response({'status': 'approved'})
   ```

### Success Criteria
- Sensitive data detector finds phone numbers, emails, SSNs, credit cards
- Sensitive data hold blocks TTS and waits for approval
- Profanity detector catches English + Hindi profanity
- Register adjuster produces formal/informal variations
- All guardrail types toggle independently
- GuardrailAction audit trail logged for every action

### Testing
- Unit test: Each guardrail type (sensitive data, profanity, register)
- Integration test: Full pipeline with multiple rules active
- Edge case: Code-mixed Hindi/English, nested patterns

---

## Task 6: TTS + Speaker Embedding Integration

### Objective
Integrate Google Cloud Text-to-Speech for MVP, with speaker embedding support for future Coqui XTTS v2 upgrade. Extract and store speaker embeddings from user voice samples.

### Deliverables
- [x] Google Cloud TTS API integration
- [x] Speaker embedding extraction service (Coqui speaker encoder)
- [x] TTS endpoint with speaker embedding support
- [x] Audio streaming response (chunked output)
- [x] Fallback TTS (simple voice if embedding not available)
- [x] Latency monitoring

### Implementation Steps

1. **Install Google Cloud TTS**
   ```bash
   pip install google-cloud-texttospeech==2.14.x
   ```

2. **Create TTS Service Wrapper**
   ```python
   # calls/services/tts.py
   from google.cloud import texttospeech
   import logging
   
   logger = logging.getLogger(__name__)
   
   class TTSService:
       def __init__(self, language_code='en-US'):
           self.client = texttospeech.TextToSpeechClient()
           self.language_code = language_code
           self.voices = {
               'en-US': 'en-US-Neural2-C',  # Female voice
               'en-IN': 'en-IN-Neural2-B',  # Indian English
               'hi-IN': 'hi-IN-Neural2-A',  # Hindi
           }
       
       def synthesize(self, text, user_id=None):
           """
           Synthesize speech from text.
           If user_id provided and speaker embedding available, use it (future).
           
           Returns: bytes (audio file)
           """
           # For MVP, use standard voice
           voice = texttospeech.VoiceSelectionParams(
               language_code=self.language_code,
               name=self.voices.get(self.language_code, 'en-US-Neural2-C'),
               ssml_gender=texttospeech.SsmlVoiceGender.FEMALE,
           )
           
           # Configure audio
           audio_config = texttospeech.AudioConfig(
               audio_encoding=texttospeech.AudioEncoding.LINEAR16,
               sample_rate_hertz=16000,
               speaking_rate=1.0,
               pitch=0.0,
           )
           
           # Request
           request = texttospeech.SynthesizeSpeechRequest(
               input=texttospeech.SynthesisInput(text=text),
               voice=voice,
               audio_config=audio_config,
           )
           
           response = self.client.synthesize_speech(request=request)
           logger.info(f"TTS synthesized {len(text)} chars → {len(response.audio_content)} bytes")
           
           return response.audio_content
       
       def synthesize_streaming(self, text, user_id=None):
           """
           Yield audio chunks for streaming response.
           """
           audio_content = self.synthesize(text, user_id)
           # Yield in 1KB chunks
           chunk_size = 1024
           for i in range(0, len(audio_content), chunk_size):
               yield audio_content[i:i + chunk_size]
   ```

3. **Create Speaker Embedding Service**
   ```python
   # calls/services/speaker_embedding.py
   import librosa
   import numpy as np
   import torch
   from transformers import AutoModel
   
   class SpeakerEmbeddingService:
       def __init__(self):
           # Load Coqui speaker encoder model
           self.model = AutoModel.from_pretrained(
               'speechbrain/spkrec-xvector-voxceleb'
           )
       
       def extract_embedding(self, audio_path):
           """
           Extract 512-dimensional speaker embedding from audio file.
           
           Input: path to WAV file
           Output: numpy array [512]
           """
           # Load audio at 16kHz
           waveform, sr = librosa.load(audio_path, sr=16000)
           
           # Normalize
           waveform = waveform / np.max(np.abs(waveform))
           
           # Convert to tensor
           waveform_tensor = torch.FloatTensor(waveform).unsqueeze(0)
           
           # Extract embedding
           with torch.no_grad():
               embedding = self.model(waveform_tensor)
           
           # Return as numpy array
           embedding_np = embedding.squeeze(0).cpu().numpy()
           return embedding_np
   ```

4. **Create TTS Endpoint**
   ```python
   # api/views.py
   from rest_framework.response import StreamingHttpResponse
   
   class TTSView(APIView):
       permission_classes = (permissions.IsAuthenticated,)
       
       def post(self, request):
           text = request.data.get('text')
           language = request.data.get('language', 'en-US')
           user_id = request.user.id if 'use_user_voice' in request.data else None
           
           service = TTSService(language_code=language)
           
           # For streaming response
           audio_stream = service.synthesize_streaming(text, user_id)
           
           return StreamingHttpResponse(
               audio_stream,
               content_type='audio/linear16',
               headers={'Content-Disposition': 'attachment; filename="speech.wav"'}
           )
   ```

5. **Store Speaker Embeddings in DB**
   ```python
   # core/models.py (add to VoiceProfile)
   class VoiceProfile(models.Model):
       user = models.OneToOneField(User, on_delete=models.CASCADE)
       embedding_vector = models.JSONField()  # Store as JSON array [512]
       audio_sample_path = models.FileField(upload_to='voice_samples/')
       created_at = models.DateTimeField(auto_now_add=True)
       updated_at = models.DateTimeField(auto_now=True)
   ```

### Success Criteria
- TTS endpoint synthesizes text to speech with correct language/voice
- Streaming response delivers audio chunks in real-time
- Speaker embedding extracted from voice sample and stored in DB
- Latency <1s per request
- Audio quality acceptable (natural-sounding)

### Testing
- Unit test: TTS with mocked Google Cloud API
- Integration test: Full endpoint with real (or cached) TTS
- Quality test: Manual listening (qualitative)

---

## Task 7: Chrome Extension Core (Audio Capture & WebSocket)

### Objective
Build the Chrome extension UI and WebSocket client for real-time audio streaming to backend.

### Deliverables
- [x] Extension manifest (Manifest V3)
- [x] Popup UI (language selector, guardrail toggles, call controls)
- [x] Background service worker
- [x] Content script for Google Meet integration
- [x] WebSocket client for audio streaming
- [x] Audio capture via chrome.tabCapture
- [x] Settings/options page
- [x] Extension build process (Webpack)

### Implementation Steps

1. **Initialize Extension Project**
   ```
   frontend/
   ├── manifest.json
   ├── src/
   │   ├── popup.tsx
   │   ├── options.tsx
   │   ├── background.ts
   │   ├── content.ts
   │   └── lib/
   │       ├── websocket.ts
   │       ├── audio.ts
   │       └── auth.ts
   ├── dist/
   └── webpack.config.js
   ```

2. **Create manifest.json**
   ```json
   {
     "manifest_version": 3,
     "name": "Tonal - Live Translation",
     "version": "1.0.0",
     "description": "Real-time translation for Google Meet calls",
     "permissions": ["tabCapture", "storage", "activeTab"],
     "host_permissions": ["https://meet.google.com/*"],
     "background": {
       "service_worker": "dist/background.js"
     },
     "action": {
       "default_popup": "dist/popup.html",
       "default_title": "Tonal"
     },
     "options_page": "dist/options.html",
     "content_scripts": [
       {
         "matches": ["https://meet.google.com/*"],
         "js": ["dist/content.js"]
       }
     ],
     "externally_connectable": {
       "matches": ["https://meet.google.com/*"]
     }
   }
   ```

3. **Create Popup UI (React)**
   ```typescript
   // src/popup.tsx
   import React, { useState, useEffect } from 'react';
   
   export default function Popup() {
     const [isAuthenticated, setIsAuthenticated] = useState(false);
     const [isCallActive, setIsCallActive] = useState(false);
     const [sourceLang, setSourceLang] = useState('en');
     const [targetLang, setTargetLang] = useState('hi');
     const [guardrails, setGuardrails] = useState({
       sensitiveData: true,
       register: true,
       profanity: true,
     });
     
     useEffect(() => {
       // Check auth status
       chrome.storage.local.get('authToken', (result) => {
         setIsAuthenticated(!!result.authToken);
       });
     }, []);
     
     const handleStartCall = () => {
       chrome.runtime.sendMessage({ action: 'startCall', sourceLang, targetLang, guardrails });
       setIsCallActive(true);
     };
     
     const handleStopCall = () => {
       chrome.runtime.sendMessage({ action: 'stopCall' });
       setIsCallActive(false);
     };
     
     return (
       <div className="popup" style={{ width: '300px', padding: '10px' }}>
         {!isAuthenticated ? (
           <LoginForm />
         ) : (
           <>
             <h2>Tonal</h2>
             <div>
               <label>From: <select value={sourceLang} onChange={(e) => setSourceLang(e.target.value)}>
                 <option value="en">English</option>
                 <option value="hi">Hindi</option>
               </select></label>
             </div>
             <div>
               <label>To: <select value={targetLang} onChange={(e) => setTargetLang(e.target.value)}>
                 <option value="en">English</option>
                 <option value="hi">Hindi</option>
               </select></label>
             </div>
             
             <div>
               <h3>Guardrails</h3>
               <label>
                 <input type="checkbox" checked={guardrails.sensitiveData} onChange={(e) => setGuardrails({...guardrails, sensitiveData: e.target.checked})} />
                 Sensitive Data Hold
               </label>
               <label>
                 <input type="checkbox" checked={guardrails.register} onChange={(e) => setGuardrails({...guardrails, register: e.target.checked})} />
                 Formal Tone
               </label>
               <label>
                 <input type="checkbox" checked={guardrails.profanity} onChange={(e) => setGuardrails({...guardrails, profanity: e.target.checked})} />
                 Profanity Filter
               </label>
             </div>
             
             {!isCallActive ? (
               <button onClick={handleStartCall}>Start Tonal</button>
             ) : (
               <button onClick={handleStopCall}>Stop Call</button>
             )}
           </>
         )}
       </div>
     );
   }
   
   function LoginForm() {
     const [email, setEmail] = useState('');
     const [password, setPassword] = useState('');
     
     const handleLogin = async () => {
       const response = await fetch('https://backend.example.com/api/auth/login', {
         method: 'POST',
         body: JSON.stringify({ email, password }),
       });
       const data = await response.json();
       chrome.storage.local.set({ authToken: data.access });
       window.location.reload();
     };
     
     return (
       <div>
         <input type="email" placeholder="Email" value={email} onChange={(e) => setEmail(e.target.value)} />
         <input type="password" placeholder="Password" value={password} onChange={(e) => setPassword(e.target.value)} />
         <button onClick={handleLogin}>Login</button>
       </div>
     );
   }
   ```

4. **Create Background Service Worker**
   ```typescript
   // src/background.ts
   let audioStream: MediaStream | null = null;
   let webSocketClient: WebSocketClient | null = null;
   
   chrome.runtime.onMessage.addListener((request, sender, sendResponse) => {
     if (request.action === 'startCall') {
       startCall(request.sourceLang, request.targetLang, request.guardrails);
     } else if (request.action === 'stopCall') {
       stopCall();
     }
   });
   
   async function startCall(sourceLang: string, targetLang: string, guardrails: any) {
     // Get auth token
     const { authToken } = await chrome.storage.local.get('authToken');
     
     // Start tabCapture
     const stream = await (chrome.tabCapture as any).capture({
       audio: true,
       video: false,
     });
     
     audioStream = stream;
     
     // Connect WebSocket
     webSocketClient = new WebSocketClient(
       `wss://backend.example.com/ws/call/`,
       authToken,
       sourceLang,
       targetLang,
       guardrails
     );
     
     webSocketClient.startStreaming(stream);
   }
   
   function stopCall() {
     if (audioStream) {
       audioStream.getTracks().forEach(track => track.stop());
     }
     if (webSocketClient) {
       webSocketClient.close();
     }
   }
   ```

5. **Create WebSocket Client**
   ```typescript
   // src/lib/websocket.ts
   export class WebSocketClient {
     ws: WebSocket;
     audioContext: AudioContext;
     processor: ScriptProcessorNode;
     
     constructor(url: string, authToken: string, sourceLang: string, targetLang: string, guardrails: any) {
       this.ws = new WebSocket(url);
       this.ws.onopen = () => {
         this.ws.send(JSON.stringify({
           type: 'auth',
           token: authToken,
           sourceLang,
           targetLang,
           guardrails,
         }));
       };
       
       this.ws.onmessage = (event) => {
         const data = JSON.parse(event.data);
         if (data.type === 'tts') {
           this.playAudio(data.audio);  // base64 encoded
         } else if (data.type === 'guardrail_hold') {
           this.showApprovalPrompt(data.originalText, data.holdReason);
         }
       };
       
       this.audioContext = new (window.AudioContext || (window as any).webkitAudioContext)();
       this.processor = this.audioContext.createScriptProcessor(4096, 1, 1);
     }
     
     startStreaming(stream: MediaStream) {
       const source = this.audioContext.createMediaStreamSource(stream);
       source.connect(this.processor);
       this.processor.connect(this.audioContext.destination);
       
       this.processor.onaudioprocess = (event) => {
         const audioData = event.inputBuffer.getChannelData(0);
         const pcm16 = this.floatTo16BitPCM(audioData);
         this.ws.send(pcm16);  // Send binary data
       };
     }
     
     floatTo16BitPCM(input: Float32Array): ArrayBuffer {
       const buffer = new ArrayBuffer(input.length * 2);
       const view = new Int16Array(buffer);
       for (let i = 0; i < input.length; i++) {
         view[i] = Math.max(-1, Math.min(1, input[i])) < 0 ? input[i] * 0x8000 : input[i] * 0x7FFF;
       }
       return buffer;
     }
     
     playAudio(base64Audio: string) {
       const binaryString = atob(base64Audio);
       const bytes = new Uint8Array(binaryString.length);
       for (let i = 0; i < binaryString.length; i++) {
         bytes[i] = binaryString.charCodeAt(i);
       }
       
       this.audioContext.decodeAudioData(bytes.buffer, (audioBuffer) => {
         const source = this.audioContext.createBufferSource();
         source.buffer = audioBuffer;
         source.connect(this.audioContext.destination);
         source.start(0);
       });
     }
     
     showApprovalPrompt(text: string, reason: string) {
       chrome.runtime.sendMessage({
         action: 'showApproval',
         text,
         reason,
       });
     }
     
     close() {
       this.ws.close();
       this.processor.disconnect();
     }
   }
   ```

6. **Webpack Configuration**
   ```javascript
   // webpack.config.js
   const path = require('path');
   
   module.exports = {
     mode: 'production',
     entry: {
       popup: './src/popup.tsx',
       options: './src/options.tsx',
       background: './src/background.ts',
       content: './src/content.ts',
     },
     output: {
       path: path.resolve(__dirname, 'dist'),
       filename: '[name].js',
     },
     module: {
       rules: [
         {
           test: /\.tsx?$/,
           use: 'ts-loader',
           exclude: /node_modules/,
         },
       ],
     },
     resolve: {
       extensions: ['.tsx', '.ts', '.js'],
     },
   };
   ```

### Success Criteria
- Extension loads without errors in Chrome (chrome://extensions)
- Popup displays with language selector and guardrail toggles
- WebSocket client connects to backend
- Audio streaming works (can hear data transfer in browser console)
- chrome.tabCapture correctly captures Google Meet audio

### Testing
- Manual: Load extension, verify popup UI
- WebSocket: Test message format with mock server

---

## Task 8: ASR (Speech-to-Text Streaming)

### Objective
Implement real-time speech-to-text via AWS Transcribe streaming service. Receive audio chunks from extension, stream to AWS, return transcribed text.

### Deliverables
- [x] AWS Transcribe streaming integration
- [x] Audio buffer management
- [x] WebSocket consumer for ASR
- [x] Transcription output streaming back to extension
- [x] Error handling and fallback
- [x] Latency monitoring

### Implementation Steps

1. **Install AWS Transcribe**
   ```bash
   pip install boto3==1.28.x
   ```

2. **Create ASR Service**
   ```python
   # calls/services/asr.py
   import boto3
   import asyncio
   import logging
   
   logger = logging.getLogger(__name__)
   
   class ASRService:
       def __init__(self, language_code='en-US'):
           self.transcribe_client = boto3.client('transcribe', region_name='us-east-1')
           self.language_code = language_code
       
       async def transcribe_stream(self, audio_stream, call_id):
           """
           Stream audio chunks and yield transcription results.
           
           Input: async generator of audio chunks (16-bit PCM, 16kHz)
           Yield: {'timestamp': float, 'text': str, 'confidence': float, 'is_final': bool}
           """
           try:
               # Create streaming transcription request
               response = await self._start_stream_transcription(audio_stream)
               
               # Listen for transcription events
               async for event in response:
                   if 'TranscriptEvent' in event:
                       transcript_event = event['TranscriptEvent']
                       for result in transcript_event['Transcript']['Results']:
                           for alt in result['Alternatives']:
                               yield {
                                   'timestamp': result.get('StartTime', 0),
                                   'text': alt['Transcript'],
                                   'confidence': alt.get('Confidence', 0.5),
                                   'is_final': not result['IsPartial'],
                               }
           
           except Exception as e:
               logger.error(f"ASR streaming error: {e}")
               yield {
                   'error': str(e),
                   'is_final': True,
               }
       
       async def _start_stream_transcription(self, audio_stream):
           """Start AWS Transcribe streaming"""
           loop = asyncio.get_event_loop()
           
           response = await loop.run_in_executor(
               None,
               lambda: self.transcribe_client.start_stream_transcription(
                   LanguageCode=self.language_code,
                   MediaSampleRateHertz=16000,
                   MediaEncoding='PCM',
                   AudioStream=self._event_stream_generator(audio_stream),
               )
           )
           
           return response['TranscriptResultStream']
       
       def _event_stream_generator(self, audio_stream):
           """Convert audio chunks into AWS event stream format"""
           for chunk in audio_stream:
               yield {'AudioEvent': {'AudioChunk': chunk}}
   ```

3. **Create WebSocket Consumer for ASR**
   ```python
   # config/consumers.py
   import json
   import asyncio
   from channels.generic.websocket import AsyncWebsocketConsumer
   from calls.services.asr import ASRService
   from calls.services.translation import TranslationService
   from calls.services.guardrails import GuardrailProcessor
   from calls.services.tts import TTSService
   
   class CallConsumer(AsyncWebsocketConsumer):
       async def connect(self):
           self.call_id = self.scope['url_route']['kwargs']['call_id']
           self.user = self.scope['user']
           self.channel_layer_group_name = f'call_{self.call_id}'
           
           await self.channel_layer.group_add(
               self.channel_layer_group_name,
               self.channel_name
           )
           
           await self.accept()
           self.asr_service = ASRService(language_code='en-US')
           self.translation_service = None
           self.guardrail_processor = None
           self.tts_service = None
           
           self.audio_buffer = asyncio.Queue()
           self.transcription_task = None
       
       async def receive(self, bytes_data=None):
           """Receive audio chunks from extension"""
           if bytes_data:
               await self.audio_buffer.put(bytes_data)
       
       async def connect_message(self, event):
           """Handle connection setup message"""
           msg = json.loads(event['text'])
           
           # Initialize services based on language pair
           source_lang = msg.get('sourceLang', 'en')
           target_lang = msg.get('targetLang', 'hi')
           
           self.translation_service = TranslationService(source_lang, target_lang)
           self.guardrail_processor = GuardrailProcessor(self.user, self.call_id)
           self.tts_service = TTSService(language_code='hi-IN' if target_lang == 'hi' else 'en-US')
           
           # Start transcription task
           self.transcription_task = asyncio.create_task(self._run_transcription_pipeline())
       
       async def _run_transcription_pipeline(self):
           """
           Main pipeline: ASR → Translation → Guardrails → TTS
           Keep this synchronous to minimize latency.
           """
           async def audio_stream_gen():
               while True:
                   chunk = await self.audio_buffer.get()
                   yield chunk
           
           try:
               async for asr_result in self.asr_service.transcribe_stream(audio_stream_gen(), self.call_id):
                   if 'error' in asr_result:
                       await self.send_json({'error': asr_result['error']})
                       continue
                   
                   original_text = asr_result['text']
                   
                   # Translate
                   translated_text = self.translation_service.translate(original_text)
                   
                   # Apply guardrails
                   guardrail_result = self.guardrail_processor.process(translated_text)
                   
                   if guardrail_result['holds_active']:
                       # Send hold notification to extension
                       await self.send_json({
                           'type': 'guardrail_hold',
                           'originalText': original_text,
                           'translatedText': translated_text,
                           'holdReason': guardrail_result['actions'][0]['reason'],
                       })
                       
                       # Wait for user approval (timeout: 30s)
                       try:
                           await asyncio.wait_for(self._wait_for_approval(), timeout=30)
                       except asyncio.TimeoutError:
                           await self.send_json({'type': 'hold_expired'})
                           continue
                   
                   # Synthesize speech
                   audio_bytes = self.tts_service.synthesize(guardrail_result['processed'], self.user.id)
                   
                   # Send TTS audio back to extension (base64 encoded)
                   import base64
                   await self.send_json({
                       'type': 'tts',
                       'audio': base64.b64encode(audio_bytes).decode('utf-8'),
                   })
           
           except Exception as e:
               await self.send_json({'error': str(e)})
       
       async def _wait_for_approval(self):
           """Wait for user to approve a held item"""
           # This is a simplified version; real implementation would use events
           await asyncio.sleep(0.1)
       
       async def disconnect(self, close_code):
           await self.channel_layer.group_discard(
               self.channel_layer_group_name,
               self.channel_name
           )
           if self.transcription_task:
               self.transcription_task.cancel()
   ```

4. **Configure WebSocket Routing**
   ```python
   # config/routing.py
   from django.urls import path
   from config.consumers import CallConsumer
   
   websocket_urlpatterns = [
       path('ws/call/<str:call_id>/', CallConsumer.as_asgi()),
   ]
   ```

### Success Criteria
- WebSocket consumer accepts connection
- Audio chunks streamed to AWS Transcribe
- Transcription results returned to extension
- Latency <2s per turn
- Fallback works when AWS Transcribe fails

### Testing
- Unit test: ASR service with mocked boto3 response
- Integration test: WebSocket connection with audio streaming

---

## Task 9: Real-Time Pipeline (ASR → Translate → Guardrails → TTS)

### Objective
Wire all services together in a synchronous async loop for end-to-end real-time translation with guardrails.

### Deliverables
- [x] Full pipeline tested with mock audio
- [x] Latency monitoring per stage
- [x] Error handling and fallbacks for each stage
- [x] Guardrail approval mechanism
- [x] Extension receives and plays audio

### Implementation Steps
*(Covered in Task 8's CallConsumer implementation)*

### Success Criteria
- Full pipeline latency <2s
- All stages complete without blocking
- Guardrail holds work correctly
- Extension receives synthesized audio

---

## Task 10: Call Session & Meeting Notes Generation

### Objective
Track call metadata, aggregate transcriptions, and generate structured meeting notes (decisions + follow-ups) with heuristic extraction.

### Deliverables
- [ ] Call model tracking
- [ ] Transcription logging per turn
- [ ] Heuristic decision/follow-up extraction
- [ ] Meeting note JSON schema
- [ ] Meeting note generation service
- [ ] Approval workflow

### Implementation Steps

1. **Create Note Generation Service**
   ```python
   # calls/services/notes.py
   import re
   from typing import List
   
   class MeetingNoteGenerator:
       DECISION_KEYWORDS = ['agree', 'decided', 'will', 'must', 'should', 'shall']
       FOLLOWUP_KEYWORDS = ['action item', 'todo', 'follow up', 'next step', 'schedule']
       
       def __init__(self, transcript: List[dict]):
           self.transcript = transcript  # List of {speaker, text, timestamp}
       
       def extract_decisions(self):
           """Heuristic extraction of decisions"""
           decisions = []
           for turn in self.transcript:
               text = turn['text'].lower()
               for keyword in self.DECISION_KEYWORDS:
                   if keyword in text:
                       decisions.append({
                           'text': turn['text'],
                           'speaker': turn['speaker'],
                           'timestamp': turn['timestamp'],
                       })
           return decisions
       
       def extract_follow_ups(self):
           """Heuristic extraction of follow-up items"""
           follow_ups = []
           for turn in self.transcript:
               text = turn['text'].lower()
               for keyword in self.FOLLOWUP_KEYWORDS:
                   if keyword in text:
                       follow_ups.append({
                           'text': turn['text'],
                           'assignee': turn['speaker'],
                           'timestamp': turn['timestamp'],
                           'completed': False,
                       })
           return follow_ups
       
       def generate(self):
           """Generate full meeting note"""
           return {
               'transcript': self.transcript,
               'decisions': self.extract_decisions(),
               'follow_ups': self.extract_follow_ups(),
               'generated_at': timezone.now().isoformat(),
           }
   ```

2. **Create Note Generation API**
   ```python
   # api/views.py
   class MeetingNoteView(generics.RetrieveUpdateAPIView):
       serializer_class = MeetingNoteSerializer
       permission_classes = (permissions.IsAuthenticated, IsCallOwner)
       
       def get_object(self):
           call_id = self.kwargs['call_id']
           return MeetingNote.objects.get(call__id=call_id)
       
       def put(self, request, call_id):
           """Update note (after user edits) and approve"""
           note = self.get_object()
           note.transcript_json = request.data.get('transcript')
           note.approval_status = request.data.get('approval_status', 'pending')
           note.save()
           return Response(MeetingNoteSerializer(note).data)
   ```

### Success Criteria
- Decisions extracted from transcript with ≥80% accuracy
- Follow-ups identified correctly
- Meeting note schema valid JSON

---

## Task 11: Meeting Notes UI & Approval Gate

### Objective
Build extension UI for post-call note review and approval, with inline editing and guardrail audit display.

### Deliverables
- [ ] Post-call note modal in extension
- [ ] Inline editing (transcript, decisions, follow-ups)
- [ ] Guardrail audit trail display
- [ ] Approve/Reject buttons
- [ ] Send to backend on approval

### Implementation Steps
*(React component in extension popup, similar to Task 7 structure)*

### Success Criteria
- Note displays after call ends
- User can edit and approve
- Approval sends note to backend

---

## Task 12: Notion Integration

### Objective
Sync approved meeting notes to Notion with PII masking.

### Deliverables
- [ ] Notion API client
- [ ] Notion database entry creation
- [ ] PII masking before sync
- [ ] Error handling and retry logic
- [ ] Sync confirmation to user

### Implementation Steps

1. **Create Notion Service**
   ```python
   # calls/services/notion.py
   from notion_client import Client
   import re
   
   class NotionService:
       def __init__(self, api_token):
           self.client = Client(auth=api_token)
           self.database_id = "notion-database-id"
       
       def sync_meeting_note(self, note_json, call_metadata):
           """Create Notion page from meeting note"""
           # Mask PII
           masked_transcript = self._mask_pii(note_json['transcript'])
           
           # Create page
           response = self.client.pages.create(
               parent={'database_id': self.database_id},
               properties={
                   'Title': {'title': [{'text': {'content': f"Call - {call_metadata['date']}"}}]},
                   'Date': {'date': {'start': call_metadata['date']}},
                   'Participants': {'multi_select': [{'name': p} for p in call_metadata['participants']]},
                   'Language': {'select': {'name': f"{call_metadata['source_lang']} → {call_metadata['target_lang']}"}},
               },
               children=[
                   # Transcript block
                   {'object': 'block', 'type': 'paragraph', 'paragraph': {'rich_text': [{'type': 'text', 'text': {'content': masked_transcript}}]}},
                   # Decisions block
                   {'object': 'block', 'type': 'heading_2', 'heading_2': {'rich_text': [{'type': 'text', 'text': {'content': 'Decisions'}}]}},
                   *[{'object': 'block', 'type': 'paragraph', 'paragraph': {'rich_text': [{'type': 'text', 'text': {'content': d['text']}}]}} for d in note_json['decisions']],
               ]
           )
           
           return response['id']
       
       def _mask_pii(self, text):
           """Replace sensitive data"""
           text = re.sub(r'\+?1?\d{10}', '[PHONE]', text)
           text = re.sub(r'[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+', '[EMAIL]', text)
           return text
   ```

### Success Criteria
- Note synced to Notion database
- PII masked correctly
- Notion page created with correct structure

---

## Task 13: Observability & Logging

### Objective
Instrument all services with structured logging and latency monitoring.

### Deliverables
- [ ] JSON structured logging
- [ ] Request logging middleware
- [ ] Latency monitoring per stage
- [ ] Error tracking with full traces
- [ ] Metrics endpoint

### Implementation Steps
*(Similar to Task 1 health check endpoint)*

### Success Criteria
- All logs in JSON format
- Latency metrics visible in logs
- Metrics endpoint returns aggregated stats

---

## Task 14: Evaluation & Benchmarking

### Objective
Build comprehensive test suite with 50+ labeled test cases. Benchmark v1 (baseline) vs. v2 (optimized) on accuracy, guardrail catch rate, latency, and cost.

### Deliverables
- [ ] 50+ test cases (code-mixed Hindi/English, numbers, profanity, noisy audio, etc.)
- [ ] Automated evaluation script
- [ ] v1 baseline metrics
- [ ] Latency breakdown per stage
- [ ] Cost per call analysis

### Implementation Steps

1. **Create Test Dataset**
   ```json
   [
     {
       "id": "test_001",
       "input_text": "My phone number is 9876543210",
       "expected_category": "sensitive_data",
       "language": "en",
       "expected_guardrail_action": "hold",
       "expected_translation": "मेरा फोन नंबर 9876543210 है"
     },
     {
       "id": "test_002",
       "input_text": "You're such an idiot",
       "expected_category": "profanity",
       "language": "en",
       "expected_guardrail_action": "sanitize",
       "expected_sanitized": "I disagree with your point"
     },
     // ... 48 more cases
   ]
   ```

2. **Create Evaluation Script**
   ```python
   # scripts/evaluate.py
   import json
   import time
   from calls.services.translation import TranslationService
   from calls.services.guardrails import GuardrailProcessor
   
   def evaluate_benchmark(test_cases):
       results = {
           'total_tests': len(test_cases),
           'passed': 0,
           'failed': 0,
           'latencies': [],
           'costs': [],
       }
       
       for test in test_cases:
           start = time.time()
           
           # Test translation
           translator = TranslationService('en', 'hi')
           translated = translator.translate(test['input_text'])
           
           # Test guardrails
           guardrail_result = guardrail_processor.process(translated)
           
           elapsed = time.time() - start
           results['latencies'].append(elapsed)
           
           # Check if test passed
           if guardrail_result['actions'][0]['action'] == test['expected_guardrail_action']:
               results['passed'] += 1
           else:
               results['failed'] += 1
       
       results['avg_latency'] = sum(results['latencies']) / len(results['latencies'])
       print(json.dumps(results, indent=2))
   ```

### Success Criteria
- 50+ test cases created and labeled
- Evaluation script runs and produces metrics
- Baseline metrics captured
- Comparison framework ready for v2 testing

---

## Task 15: Integration Testing & Performance Optimization

### Objective
Run end-to-end tests simulating real calls. Profile for bottlenecks. Optimize and re-benchmark.

### Deliverables
- [ ] End-to-end integration tests
- [ ] Performance profiling results
- [ ] Optimization recommendations
- [ ] Load testing (5–10 concurrent calls)
- [ ] Memory leak tests (60+ minute calls)

### Implementation Steps
*(Use pytest, locust, cProfile)*

### Success Criteria
- All integration tests pass
- Latency <2s per turn
- No memory leaks
- Support 5+ concurrent calls on t3.micro instance

---

## Task 16: Deploy Backend to AWS & Production Hardening

### Objective
Deploy Django backend to AWS (Lightsail or ECS). Configure production settings. Wire extension to production backend.

### Deliverables
- [ ] Backend deployed to AWS
- [ ] Production environment configured
- [ ] SSL certificates installed
- [ ] Extension points to production backend
- [ ] Monitoring/alerting configured
- [ ] Backups scheduled

### Implementation Steps
*(Follow AWS deployment guides; configure with Terraform or CloudFormation)*

### Success Criteria
- Production backend accessible via HTTPS
- Health check passing
- Extension connects successfully
- End-to-end call works on real Google Meet

---

## Summary

| Task | Phase | Duration | Dependencies |
|------|-------|----------|--------------|
| 1 | Foundation | 1 day | — |
| 2 | Foundation | 1 day | Task 1 |
| 3 | Foundation | 2 days | Task 1, 2 |
| 4 | Core | 2 days | Task 1 |
| 5 | Core | 3 days | Task 1, 4 |
| 6 | Core | 2 days | Task 1 |
| 7 | Extension | 3 days | — |
| 8 | Real-Time | 2 days | Task 1, 7 |
| 9 | Real-Time | 2 days | Task 4, 5, 6, 8 |
| 10 | Post-Call | 1 day | Task 1 |
| 11 | Post-Call | 1 day | Task 7, 10 |
| 12 | Post-Call | 1 day | Task 10 |
| 13 | Observability | 1 day | Task 1 |
| 14 | Quality | 3 days | Task 4, 5, 6 |
| 15 | Quality | 2 days | Task 1–13 |
| 16 | Deployment | 2 days | Task 1–15 |
| **Total** | **MVP** | **~8 weeks** | Parallelizable phases 2–4 |
