from flask_sqlalchemy import SQLAlchemy
from datetime import datetime, timezone
from decimal import Decimal
from werkzeug.security import generate_password_hash, check_password_hash

from app.utils.permissions import dump_module_permissions, parse_module_permissions

db = SQLAlchemy()


judicial_process_benefit_legal_theses = db.Table(
    'judicial_process_benefit_legal_theses',
    db.Column('id', db.Integer, primary_key=True),
    db.Column('benefit_id', db.Integer, db.ForeignKey('judicial_process_benefits.id'), nullable=False, index=True),
    db.Column('legal_thesis_id', db.Integer, db.ForeignKey('judicial_legal_theses.id'), nullable=False, index=True),
    db.Column('source_section', db.String(255)),
    db.Column('created_at', db.DateTime, default=datetime.now, nullable=False),
    db.UniqueConstraint(
        'benefit_id',
        'legal_thesis_id',
        name='uq_judicial_process_benefit_legal_theses'
    ),
)


judicial_process_attachment_benefits = db.Table(
    'judicial_process_attachment_benefits',
    db.Column('id', db.Integer, primary_key=True),
    db.Column('attachment_id', db.Integer, db.ForeignKey('judicial_process_attachments.id'), nullable=False, index=True),
    db.Column('benefit_id', db.Integer, db.ForeignKey('judicial_process_benefits.id'), nullable=False, index=True),
    db.Column('created_at', db.DateTime, default=datetime.now, nullable=False),
    db.UniqueConstraint(
        'attachment_id',
        'benefit_id',
        name='uq_judicial_process_attachment_benefits'
    ),
)


class LawFirm(db.Model):
    """Tabela law_firms - Escritórios de advocacia que usam o sistema"""
    __tablename__ = 'law_firms'
    
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(255), nullable=False)  # Razão social
    trade_name = db.Column(db.String(255))  # Nome fantasia
    cnpj = db.Column(db.String(20), unique=True, nullable=False, index=True)
    
    # Endereço
    street = db.Column(db.String(255))
    number = db.Column(db.String(20))
    complement = db.Column(db.String(100))
    district = db.Column(db.String(150))
    city = db.Column(db.String(150))
    state = db.Column(db.String(50))
    zip_code = db.Column(db.String(20))
    
    # Contato
    phone = db.Column(db.String(50))
    email = db.Column(db.String(255))
    website = db.Column(db.String(255))
    
    # Status e configurações
    is_active = db.Column(db.Boolean, default=True)
    subscription_plan = db.Column(db.String(50), default='trial')  # trial, basic, premium, enterprise
    subscription_expires_at = db.Column(db.DateTime)
    max_users = db.Column(db.Integer, default=5)
    max_cases = db.Column(db.Integer, default=50)
    
    # Auditoria
    created_at = db.Column(db.DateTime, default=datetime.now)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)
    
    # Relacionamentos
    users = db.relationship('User', back_populates='law_firm', cascade='all, delete-orphan')
    
    def __repr__(self):
        return f'<LawFirm {self.name}>'


class User(db.Model):
    """Tabela users - Usuários do sistema"""
    __tablename__ = 'users'
    
    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)
    
    # Dados pessoais
    name = db.Column(db.String(255), nullable=False)
    email = db.Column(db.String(255), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    
    # Dados profissionais
    oab_number = db.Column(db.String(50))  # Opcional, só para advogados
    phone = db.Column(db.String(50))
    
    # Login com Google (opcional): 'sub' é o ID imutável da conta Google
    google_sub = db.Column(db.String(64), unique=True, nullable=True, index=True)
    google_linked_at = db.Column(db.DateTime, nullable=True)
    # Foto de perfil: URL no CDN do Google, reescrita a cada login com Google
    google_picture_url = db.Column(db.String(512), nullable=True)
    # Adoção do login com Google (tela de Atividade de Usuários)
    google_last_login_at = db.Column(db.DateTime, nullable=True)
    google_login_count = db.Column(db.Integer, nullable=False, default=0, server_default='0')

    # Permissões e status
    role = db.Column(db.String(30), nullable=False, default='user')  # admin, lawyer, assistant, user
    module_permissions = db.Column(db.Text, nullable=True)
    is_active = db.Column(db.Boolean, default=True)
    is_verified = db.Column(db.Boolean, default=False)
    
    # Controle de sessão
    last_login = db.Column(db.DateTime)
    last_activity = db.Column(db.DateTime)
    
    # Auditoria
    created_at = db.Column(db.DateTime, default=datetime.now)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)
    
    # Relacionamentos
    law_firm = db.relationship('LawFirm', back_populates='users')
    
    def set_password(self, password):
        """Define a senha do usuário (hash)"""
        self.password_hash = generate_password_hash(password)
    
    def check_password(self, password):
        """Verifica se a senha está correta"""
        return check_password_hash(self.password_hash, password)

    def get_module_permissions(self):
        """Retorna a lista de permissoes de modulo normalizadas."""
        return parse_module_permissions(self.module_permissions, self.role)

    def set_module_permissions(self, permissions):
        """Salva a lista de permissoes de modulo como JSON."""
        self.module_permissions = dump_module_permissions(permissions, self.role)
    
    def to_dict(self):
        """Retorna um dicionário com os dados do usuário"""
        return {
            'id': self.id,
            'name': self.name,
            'email': self.email,
            'role': self.role,
            'module_permissions': self.get_module_permissions(),
            'oab_number': self.oab_number,
            'phone': self.phone,
            'is_active': self.is_active,
            'law_firm': {
                'id': self.law_firm.id,
                'name': self.law_firm.name,
                'trade_name': self.law_firm.trade_name,
                'cnpj': self.law_firm.cnpj
            } if self.law_firm else None,
            'last_login': self.last_login.isoformat() if self.last_login else None,
            'created_at': self.created_at.isoformat() if self.created_at else None
        }
    
    def __repr__(self):
        return f'<User {self.email}>'


class Client(db.Model):
    """Tabela clients - Empresas autoras dos casos"""
    __tablename__ = 'clients'
    
    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)
    name = db.Column(db.String(255), nullable=False)  # Razão social
    cnpj = db.Column(db.String(20), nullable=False, index=True)
    street = db.Column(db.String(255))
    number = db.Column(db.String(20))
    district = db.Column(db.String(150))
    city = db.Column(db.String(150))
    state = db.Column(db.String(50))
    zip_code = db.Column(db.String(20))
    has_branches = db.Column(db.Boolean, default=False)
    branches_description = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.now)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)
    
    # Relacionamentos
    law_firm = db.relationship('LawFirm')
    cases = db.relationship('Case', back_populates='client')
    judicial_processes_as_plaintiff = db.relationship(
        'JudicialProcess',
        foreign_keys='JudicialProcess.plaintiff_client_id',
        back_populates='plaintiff_client'
    )
    
    def __repr__(self):
        return f'<Client {self.name}>'


class JudicialDefendant(db.Model):
    """Tabela judicial_defendants - Polos passivos (réus) dos processos judiciais."""
    __tablename__ = 'judicial_defendants'
    __table_args__ = (
        db.UniqueConstraint('law_firm_id', 'name', name='uq_judicial_defendants_law_firm_name'),
    )

    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)
    name = db.Column(db.String(255), nullable=False, index=True)
    is_active = db.Column(db.Boolean, default=True)

    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)

    law_firm = db.relationship('LawFirm')
    judicial_processes = db.relationship(
        'JudicialProcess',
        foreign_keys='JudicialProcess.defendant_id',
        back_populates='defendant'
    )

    def __repr__(self):
        return f'<JudicialDefendant {self.name}>'


class Court(db.Model):
    """Tabela courts - Varas judiciais"""
    __tablename__ = 'courts'
    
    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)
    tribunal = db.Column(db.String(255))
    secao_judiciaria = db.Column(db.String(255))
    subsecao_judiciaria = db.Column(db.String(255))
    orgao_julgador = db.Column(db.String(255))
    city = db.Column(db.String(150))
    state = db.Column(db.String(50))
    created_at = db.Column(db.DateTime, default=datetime.now)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)
    
    # Relacionamentos
    law_firm = db.relationship('LawFirm')
    cases = db.relationship('Case', back_populates='court')

    # Compatibilidade legada com código que ainda usa os nomes antigos.
    section = db.synonym('secao_judiciaria')
    vara_name = db.synonym('orgao_julgador')
    
    def __repr__(self):
        return f'<Court {self.orgao_julgador}>'


class Lawyer(db.Model):
    """Tabela lawyers - Advogados"""
    __tablename__ = 'lawyers'
    
    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)
    name = db.Column(db.String(255), nullable=False)
    oab_number = db.Column(db.String(50), nullable=False, unique=True)
    oab_uf = db.Column(db.String(2))  # UF da OAB — exigida pelo Comunica PJe; sem UF o advogado não é monitorado
    email = db.Column(db.String(255))
    phone = db.Column(db.String(50))
    is_default_for_publications = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.now)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)
    
    # Relacionamentos
    law_firm = db.relationship('LawFirm')
    case_lawyers = db.relationship('CaseLawyer', back_populates='lawyer')
    
    def __repr__(self):
        return f'<Lawyer {self.name} - OAB: {self.oab_number}>'


class CaseStatus(db.Model):
    """Tabela case_status - Situações do processo"""
    __tablename__ = 'case_status'
    
    id = db.Column(db.Integer, primary_key=True)
    status_name = db.Column(db.String(100), nullable=False, unique=True)
    status_order = db.Column(db.Integer, nullable=False)
    description = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.now)
    
    # Relacionamento
    cases = db.relationship('Case', back_populates='status_obj')
    
    def __repr__(self):
        return f'<CaseStatus {self.status_name}>'


class Case(db.Model):
    """Tabela cases - Casos jurídicos"""
    __tablename__ = 'cases'
    
    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)
    client_id = db.Column(db.Integer, db.ForeignKey('clients.id'), nullable=False, index=True)
    court_id = db.Column(db.Integer, db.ForeignKey('courts.id'), index=True)
    case_status_id = db.Column(db.Integer, db.ForeignKey('case_status.id'), default=1, index=True)
    title = db.Column(db.String(255), nullable=False)
    case_type = db.Column(db.String(50), nullable=False)
    fap_start_year = db.Column(db.SmallInteger)
    fap_end_year = db.Column(db.SmallInteger)
    facts_summary = db.Column(db.Text)
    thesis_summary = db.Column(db.Text)
    prescription_summary = db.Column(db.Text)
    value_cause = db.Column(db.Numeric(15, 2))
    status = db.Column(db.String(30), default='draft')
    filing_date = db.Column(db.Date)
    created_at = db.Column(db.DateTime, default=datetime.now)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)
    
    # Relacionamentos
    law_firm = db.relationship('LawFirm')
    client = db.relationship('Client', back_populates='cases')
    court = db.relationship('Court', back_populates='cases')
    status_obj = db.relationship('CaseStatus', back_populates='cases')
    case_lawyers = db.relationship('CaseLawyer', back_populates='case', cascade='all, delete-orphan')
    competences = db.relationship('CaseCompetence', back_populates='case', cascade='all, delete-orphan')
    benefits = db.relationship('CaseBenefit', back_populates='case', cascade='all, delete-orphan')
    documents = db.relationship('Document', back_populates='case', cascade='all, delete-orphan')
    petitions = db.relationship('Petition', back_populates='case', cascade='all, delete-orphan')
    
    def __repr__(self):
        return f'<Case {self.title}>'


class CaseLawyer(db.Model):
    """Tabela case_lawyers - Relacionamento entre casos e advogados"""
    __tablename__ = 'case_lawyers'
    
    id = db.Column(db.Integer, primary_key=True)
    case_id = db.Column(db.Integer, db.ForeignKey('cases.id'), nullable=False, index=True)
    lawyer_id = db.Column(db.Integer, db.ForeignKey('lawyers.id'), nullable=False, index=True)
    role = db.Column(db.String(50))  # Função do advogado no caso
    created_at = db.Column(db.DateTime, default=datetime.now)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)
    
    # Relacionamentos
    case = db.relationship('Case', back_populates='case_lawyers')
    lawyer = db.relationship('Lawyer', back_populates='case_lawyers')
    
    def __repr__(self):
        return f'<CaseLawyer Case: {self.case_id}, Lawyer: {self.lawyer_id}>'


class CaseCompetence(db.Model):
    """Tabela case_competences - Competências dos casos"""
    __tablename__ = 'case_competences'
    
    id = db.Column(db.Integer, primary_key=True)
    case_id = db.Column(db.Integer, db.ForeignKey('cases.id'), nullable=False, index=True)
    competence_month = db.Column(db.SmallInteger, nullable=False)  # 1 a 12
    competence_year = db.Column(db.SmallInteger, nullable=False)
    status = db.Column(db.Enum('prescribed', 'valid', name='competence_status'), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.now)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)
    
    # Relacionamentos
    case = db.relationship('Case', back_populates='competences')
    
    def __repr__(self):
        return f'<CaseCompetence {self.competence_month}/{self.competence_year}>'


class CaseBenefit(db.Model):
    """Tabela case_benefits - Benefícios relacionados aos casos"""
    __tablename__ = 'case_benefits'
    
    id = db.Column(db.Integer, primary_key=True)
    case_id = db.Column(db.Integer, db.ForeignKey('cases.id'), nullable=False, index=True)
    benefit_number = db.Column(db.String(50), nullable=False, index=True)
    benefit_type = db.Column(db.String(10), nullable=False)  # B91, B94, etc.
    insured_name = db.Column(db.String(255), nullable=False)
    insured_nit = db.Column(db.String(50))
    numero_cat = db.Column(db.String(100))
    numero_bo = db.Column(db.String(100))
    data_inicio_beneficio = db.Column(db.Date)
    data_fim_beneficio = db.Column(db.Date)
    accident_date = db.Column(db.Date)
    accident_company_name = db.Column(db.String(255))
    accident_summary = db.Column(db.Text)  # Resumo do acidente
    fap_reason = db.Column(db.String(100))  # Motivo/Enquadramento FAP (movido de Case para CaseBenefit)
    fap_reason_id = db.Column(db.Integer, db.ForeignKey('fap_reasons.id'), index=True)  # Foreign key para fap_reasons
    fap_vigencia_years = db.Column(db.String(500))  # Anos de vigência FAP (comma-separated, ex: "2019,2020,2021")
    notes = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.now)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)
    
    # Relacionamentos
    case = db.relationship('Case', back_populates='benefits')
    documents = db.relationship('Document', back_populates='related_benefit')
    fap_reason_obj = db.relationship('FapReason', foreign_keys=[fap_reason_id])
    
    def __repr__(self):
        return f'<CaseBenefit {self.benefit_number}>'


class FapReason(db.Model):
    """Tabela fap_reasons - Motivos de contestação FAP"""
    __tablename__ = 'fap_reasons'
    
    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)
    display_name = db.Column(db.String(100), nullable=False)  # Nome simples para exibição no select
    description = db.Column(db.Text)  # Descrição completa do motivo
    template_id = db.Column(db.Integer, db.ForeignKey('case_templates.id'), index=True)  # Template relacionado (opcional)
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.now)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)
    
    # Relacionamentos
    law_firm = db.relationship('LawFirm')
    template = db.relationship('CaseTemplate', foreign_keys=[template_id])
    
    def __repr__(self):
        return f'<FapReason {self.display_name}>'


class Document(db.Model):
    """Tabela documents - Documentos dos casos"""
    __tablename__ = 'documents'
    
    id = db.Column(db.Integer, primary_key=True)
    case_id = db.Column(db.Integer, db.ForeignKey('cases.id'), nullable=False, index=True)
    related_benefit_id = db.Column(db.Integer, db.ForeignKey('case_benefits.id'), index=True)
    original_filename = db.Column(db.String(255), nullable=False)
    file_path = db.Column(db.String(500), nullable=False)
    document_type = db.Column(db.String(50), nullable=False)
    description = db.Column(db.Text)
    use_in_ai = db.Column(db.Boolean, default=True)
    
    # Campos para análise de IA
    ai_summary = db.Column(db.Text)  # Resumo gerado pela IA sobre informações importantes
    ai_processed_at = db.Column(db.DateTime)  # Data/hora do processamento pela IA
    ai_status = db.Column(db.String(20), default='pending')  # pending, processing, completed, error
    ai_error_message = db.Column(db.Text)  # Mensagem de erro caso o processamento falhe
    
    uploaded_by_user_id = db.Column(db.Integer)  # FK de usuário (futuro)
    uploaded_at = db.Column(db.DateTime, default=datetime.now)
    
    # Relacionamentos
    case = db.relationship('Case', back_populates='documents')
    related_benefit = db.relationship('CaseBenefit', back_populates='documents')
    
    def __repr__(self):
        return f'<Document {self.original_filename}>'


class Petition(db.Model):
    """Tabela petitions - Petições geradas pela IA"""
    __tablename__ = 'petitions'
    
    id = db.Column(db.Integer, primary_key=True)
    case_id = db.Column(db.Integer, db.ForeignKey('cases.id'), nullable=False, index=True)
    version = db.Column(db.Integer, nullable=False)  # Número da versão (1, 2, 3...)
    title = db.Column(db.String(255), nullable=False)  # Título da petição
    content = db.Column(db.Text, nullable=False)  # Conteúdo completo da petição
    
    # Arquivo DOCX gerado
    file_path = db.Column(db.String(500))  # Caminho do arquivo DOCX (para casos FAP)
    
    # Metadados da geração
    generated_at = db.Column(db.DateTime, default=datetime.now)
    generated_by_user_id = db.Column(db.Integer)  # FK de usuário (futuro)
    
    # Status da geração
    status = db.Column(db.String(20), default='completed')  # pending, processing, completed, error
    error_message = db.Column(db.Text)  # Mensagem de erro caso falhe
    
    # Contexto usado na geração (para referência)
    context_summary = db.Column(db.Text)  # Resumo do contexto usado (docs, benefícios, etc.)
    
    # Relacionamentos
    case = db.relationship('Case', back_populates='petitions')
    
    def __repr__(self):
        return f'<Petition v{self.version} - Case {self.case_id}>'


class FapContestationClassifierPromptVersion(db.Model):
    """Versões do prompt markdown usado na classificação de contestações FAP."""
    __tablename__ = 'fap_contestation_classifier_prompt_versions'

    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)
    version = db.Column(db.Integer, nullable=False)
    prompt_markdown = db.Column(db.Text, nullable=False)
    prompt_hash = db.Column(db.String(64), nullable=False, index=True)
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    created_by_user_id = db.Column(db.Integer, db.ForeignKey('users.id'), index=True)
    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now, nullable=False)

    law_firm = db.relationship('LawFirm')
    created_by_user = db.relationship('User')

    def __repr__(self):
        return f'<FapContestationClassifierPromptVersion v{self.version} - LawFirm {self.law_firm_id}>'


class FapContestationClassifierReferenceVersion(db.Model):
    """Versões do markdown de referência técnico-jurídica do classificador FAP."""
    __tablename__ = 'fap_contestation_classifier_reference_versions'

    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)
    version = db.Column(db.Integer, nullable=False)
    reference_markdown = db.Column(db.Text, nullable=False)
    reference_summary_markdown = db.Column(db.Text)
    reference_hash = db.Column(db.String(64), nullable=False, index=True)
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    created_by_user_id = db.Column(db.Integer, db.ForeignKey('users.id'), index=True)
    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now, nullable=False)

    law_firm = db.relationship('LawFirm')
    created_by_user = db.relationship('User')

    def __repr__(self):
        return f'<FapContestationClassifierReferenceVersion v{self.version} - LawFirm {self.law_firm_id}>'


class FapContestationClassifierSetting(db.Model):
    """Configurações do classificador FAP por escritório."""
    __tablename__ = 'fap_contestation_classifier_settings'

    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True, unique=True)
    selected_model = db.Column(db.String(255), nullable=True)
    created_by_user_id = db.Column(db.Integer, db.ForeignKey('users.id'), index=True)
    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now, nullable=False)

    law_firm = db.relationship('LawFirm')
    created_by_user = db.relationship('User')

    def __repr__(self):
        return f'<FapContestationClassifierSetting LawFirm {self.law_firm_id}>'


class AiDocumentSummary(db.Model):
    """Tabela ai_document_summaries - Documentos para resumo por IA"""
    __tablename__ = 'ai_document_summaries'
    
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)
    
    # Informações do arquivo
    original_filename = db.Column(db.String(255), nullable=False)
    file_path = db.Column(db.String(500), nullable=False)
    file_size = db.Column(db.Integer)  # Tamanho em bytes
    file_type = db.Column(db.String(50))  # PDF, DOCX, TXT, etc.
    
    # Status e resumo
    status = db.Column(db.String(20), default='pending')  # pending, processing, completed, error
    summary_text = db.Column(db.Text)  # Resumo gerado pela IA
    error_message = db.Column(db.Text)  # Mensagem de erro caso falhe
    
    # Metadados
    processed_at = db.Column(db.DateTime)  # Data/hora do processamento
    uploaded_at = db.Column(db.DateTime, default=datetime.now)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)
    
    # Relacionamentos
    user = db.relationship('User')
    law_firm = db.relationship('LawFirm')
    
    def __repr__(self):
        return f'<AiDocumentSummary {self.original_filename}>'


class JudicialSentenceAnalysis(db.Model):
    """Tabela judicial_sentence_analysis - Análise de sentenças judiciais por IA"""
    __tablename__ = 'judicial_sentence_analysis'
    
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)
    
    # Informações do arquivo da sentença
    original_filename = db.Column(db.String(255), nullable=False)
    file_path = db.Column(db.String(500), nullable=False)
    file_size = db.Column(db.Integer)  # Tamanho em bytes
    file_type = db.Column(db.String(50))  # PDF, DOCX, TXT, etc.
    
    # Informações do arquivo da petição inicial (opcional)
    petition_filename = db.Column(db.String(255))
    petition_file_path = db.Column(db.String(500))
    petition_file_size = db.Column(db.Integer)
    petition_file_type = db.Column(db.String(50))
    
    # Número do processo judicial (opcional, para vincular ao painel de processos)
    process_number = db.Column(db.String(25), index=True)  # CNJ format: NNNNNNN-DD.AAAA.J.TR.OOOO
    
    # Status e análise
    status = db.Column(db.String(20), default='pending')  # pending, processing, completed, error
    analysis_result = db.Column(db.Text)  # Resultado da análise pela IA
    errors_analysis_result = db.Column(db.Text)  # Resultado da análise de erros materiais e omissões
    error_message = db.Column(db.Text)  # Mensagem de erro caso falhe
    
    # Metadados
    processed_at = db.Column(db.DateTime)  # Data/hora do processamento
    uploaded_at = db.Column(db.DateTime, default=datetime.now)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)
    
    # Relacionamentos
    user = db.relationship('User')
    law_firm = db.relationship('LawFirm')
    appeals = db.relationship('JudicialAppeal', back_populates='sentence_analysis', cascade='all, delete-orphan')
    
    def __repr__(self):
        return f'<JudicialSentenceAnalysis {self.original_filename}>'


class JudicialAppeal(db.Model):
    """Tabela judicial_appeals - Recursos judiciais gerados por IA"""
    __tablename__ = 'judicial_appeals'
    
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)
    sentence_analysis_id = db.Column(db.Integer, db.ForeignKey('judicial_sentence_analysis.id'), nullable=False, index=True)
    
    # Informações do recurso
    appeal_type = db.Column(db.String(100), nullable=False)  # Apelação, Embargos de Declaração, Agravo, etc.
    user_notes = db.Column(db.Text)  # Observações e argumentos adicionais do usuário
    
    # Status e resultado
    status = db.Column(db.String(20), default='pending')  # pending, processing, completed, error
    generated_content = db.Column(db.Text)  # Conteúdo gerado pela IA
    generated_file_path = db.Column(db.String(500))  # Caminho do arquivo DOCX gerado
    error_message = db.Column(db.Text)  # Mensagem de erro caso falhe
    
    # Metadados
    created_at = db.Column(db.DateTime, default=datetime.now)
    processed_at = db.Column(db.DateTime)  # Data/hora do processamento
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)
    
    # Relacionamentos
    user = db.relationship('User')
    law_firm = db.relationship('LawFirm')
    sentence_analysis = db.relationship('JudicialSentenceAnalysis', back_populates='appeals')
    
    def __repr__(self):
        return f'<JudicialAppeal {self.appeal_type} - Sentence #{self.sentence_analysis_id}>'


class KnowledgeBase(db.Model):
    """Tabela knowledge_base - Base de conhecimento com arquivos do escritório"""
    __tablename__ = 'knowledge_base'
    __table_args__ = (
        # Cobre a varredura de tags do dashboard (só law_firm_id + is_active +
        # tags): com tags no índice, o MySQL não precisa ler as linhas.
        db.Index('ix_knowledge_base_law_firm_active_tags',
                 'law_firm_id', 'is_active', 'tags'),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)
    
    # Informações do arquivo
    original_filename = db.Column(db.String(255), nullable=False)
    file_path = db.Column(db.String(500), nullable=False)
    file_size = db.Column(db.Integer)  # Tamanho em bytes
    file_type = db.Column(db.String(50))  # PDF, DOCX, TXT, etc.
    file_hash = db.Column(db.String(64), index=True)  # SHA-256 do conteúdo do arquivo
    source_url = db.Column(db.String(500))  # original fora do sistema (ex.: PDF protocolado no Drive)
    
    # Descrição e categorização
    description = db.Column(db.Text)
    category = db.Column(db.String(100))  # Jurisprudência, Legislação, Modelos, etc.
    tags = db.Column(db.String(500))  # Tags separadas por vírgula
    lawsuit_number = db.Column(db.String(100))  # Número do processo judicial (opcional)
    
    # Status
    is_active = db.Column(db.Boolean, default=True)
    processing_status = db.Column(db.String(20), default='pending')  # pending, processing, completed, error
    processing_error_message = db.Column(db.Text)
    processed_at = db.Column(db.DateTime)
    
    # Auditoria
    uploaded_at = db.Column(db.DateTime, default=datetime.now)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)
    
    # Relacionamentos
    user = db.relationship('User')
    law_firm = db.relationship('LawFirm')
    
    def __repr__(self):
        return f'<KnowledgeBase {self.original_filename}>'


class KnowledgeCategory(db.Model):
    """Tabela knowledge_categories - Categorias para organização da base de conhecimento"""
    __tablename__ = 'knowledge_categories'
    
    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)
    
    # Informações da categoria
    name = db.Column(db.String(100), nullable=False)
    icon = db.Column(db.String(50))  # Emoji ou classe de ícone Bootstrap
    description = db.Column(db.Text)
    color = db.Column(db.String(20))  # Cor em hexadecimal
    
    # Ordem de exibição
    display_order = db.Column(db.Integer, default=0)
    
    # Status
    is_active = db.Column(db.Boolean, default=True)
    
    # Auditoria
    created_at = db.Column(db.DateTime, default=datetime.now)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)
    
    # Relacionamentos
    law_firm = db.relationship('LawFirm')
    
    def __repr__(self):
        return f'<KnowledgeCategory {self.name}>'


class KnowledgeTag(db.Model):
    """Tabela knowledge_tags - Tags para marcação da base de conhecimento"""
    __tablename__ = 'knowledge_tags'
    
    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)
    
    # Informações da tag
    name = db.Column(db.String(100), nullable=False)
    icon = db.Column(db.String(50))  # Emoji ou classe de ícone Bootstrap
    description = db.Column(db.Text)
    color = db.Column(db.String(20), default='#007bff')  # Cor em hexadecimal
    
    # Ordem de exibição
    display_order = db.Column(db.Integer, default=0)
    
    # Status
    is_active = db.Column(db.Boolean, default=True)
    
    # Auditoria
    created_at = db.Column(db.DateTime, default=datetime.now)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)
    
    # Relacionamentos
    law_firm = db.relationship('LawFirm')
    
    def __repr__(self):
        return f'<KnowledgeTag {self.name}>'


class KnowledgeChatHistory(db.Model):
    """Tabela knowledge_chat_history - Histórico de perguntas e respostas do chat da base de conhecimento"""
    __tablename__ = 'knowledge_chat_history'
    
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)
    chat_session_id = db.Column(db.Integer, db.ForeignKey('knowledge_chat_sessions.id'), index=True)
    
    # Pergunta e resposta
    question = db.Column(db.Text, nullable=False)
    answer = db.Column(db.Text, nullable=False)
    sources = db.Column(db.Text)  # JSON array com as fontes utilizadas
    
    # Métricas
    response_time_ms = db.Column(db.Integer)  # Tempo de resposta em milissegundos
    tokens_used = db.Column(db.Integer)  # Quantidade de tokens utilizados
    
    # Feedback do usuário (opcional)
    user_rating = db.Column(db.Integer)  # 1-5 estrelas
    user_feedback = db.Column(db.Text)  # Comentário do usuário
    
    # Auditoria
    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)
    
    # Relacionamentos
    user = db.relationship('User')
    law_firm = db.relationship('LawFirm')
    chat_session = db.relationship('KnowledgeChatSession', back_populates='messages')
    
    def __repr__(self):
        return f'<KnowledgeChatHistory {self.id}>'


class AgentTokenUsage(db.Model):
    """Tabela agent_token_usage - Log de uso de tokens por ação dos agentes."""
    __tablename__ = 'agent_token_usage'

    id = db.Column(db.Integer, primary_key=True)

    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), index=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), index=True)
    chat_session_id = db.Column(db.Integer, db.ForeignKey('knowledge_chat_sessions.id'), index=True)

    agent_name = db.Column(db.String(120), nullable=False, index=True)
    action_name = db.Column(db.String(160), nullable=False, index=True)
    model_name = db.Column(db.String(120), index=True)
    model_provider = db.Column(db.String(80), index=True)
    request_id = db.Column(db.String(120), index=True)
    message_role = db.Column(db.String(40), index=True)
    finish_reason = db.Column(db.String(80), index=True)
    status = db.Column(db.String(20), default='success', index=True)
    error_message = db.Column(db.Text)

    message_index = db.Column(db.Integer)
    latency_ms = db.Column(db.Integer)
    input_tokens = db.Column(db.Integer, default=0)
    output_tokens = db.Column(db.Integer, default=0)
    total_tokens = db.Column(db.Integer, default=0, nullable=False, index=True)
    estimated_cost_usd = db.Column(db.Numeric(14, 8), default=Decimal('0'))
    currency = db.Column(db.String(10), default='USD')

    usage_payload = db.Column(db.JSON)
    metadata_payload = db.Column(db.JSON)

    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)

    user = db.relationship('User')
    law_firm = db.relationship('LawFirm')
    chat_session = db.relationship('KnowledgeChatSession')

    def __repr__(self):
        return f'<AgentTokenUsage {self.agent_name}:{self.action_name} total={self.total_tokens}>'


class AgentExecutionHistory(db.Model):
    """Tabela agent_execution_history - Histórico completo de execuções de agentes com contexto full."""
    __tablename__ = 'agent_execution_history'

    id = db.Column(db.Integer, primary_key=True)

    # Relacionamento com token usage (opcional, para linking)
    agent_token_usage_id = db.Column(db.Integer, db.ForeignKey('agent_token_usage.id'), index=True)

    # Identificadores
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), index=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), index=True)
    chat_session_id = db.Column(db.Integer, db.ForeignKey('knowledge_chat_sessions.id'), index=True)

    # Agente e ação
    agent_name = db.Column(db.String(120), nullable=False, index=True)
    action_name = db.Column(db.String(160), nullable=False, index=True)
    agent_type = db.Column(db.String(80), nullable=False, index=True)  # 'fap_classifier', 'knowledge_query', etc.

    # Prompts e contexto
    system_prompt = db.Column(db.Text)
    user_prompt = db.Column(db.Text)
    model_response = db.Column(db.Text)

    # Histórico de mensagens (JSON)
    full_messages_history = db.Column(db.JSON)

    # Metadados de execução
    model_name = db.Column(db.String(120), index=True)
    model_provider = db.Column(db.String(80), index=True)
    status = db.Column(db.String(20), default='success', index=True)
    error_message = db.Column(db.Text)

    # Resultado/output
    result_data = db.Column(db.JSON)  # Dados estruturados do resultado

    # Auditoria
    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)

    # Relacionamentos
    agent_token_usage = db.relationship('AgentTokenUsage')
    user = db.relationship('User')
    law_firm = db.relationship('LawFirm')
    chat_session = db.relationship('KnowledgeChatSession')

    def __repr__(self):
        return f'<AgentExecutionHistory {self.agent_type}:{self.action_name} id={self.id}>'


class KnowledgeSummary(db.Model):
    """Tabela knowledge_summaries - Resumos gerados pela IA para arquivos da base de conhecimento"""
    __tablename__ = 'knowledge_summaries'
    
    id = db.Column(db.Integer, primary_key=True)
    knowledge_base_id = db.Column(db.Integer, db.ForeignKey('knowledge_base.id'), nullable=False, index=True)
    
    # Dados do resumo
    payload = db.Column(db.JSON, nullable=False)  # JSON com o resumo e metadados
    
    # Auditoria
    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)
    
    # Relacionamentos
    knowledge_base = db.relationship('KnowledgeBase')
    
    def __repr__(self):
        return f'<KnowledgeSummary {self.id}>'


class KnowledgeChatSession(db.Model):
    """Tabela knowledge_chat_sessions - Conversas do chat da base de conhecimento"""
    __tablename__ = 'knowledge_chat_sessions'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)
    title = db.Column(db.String(255), nullable=False, default='Novo chat')
    is_active = db.Column(db.Boolean, default=True, nullable=False, index=True)

    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now, nullable=False, index=True)

    user = db.relationship('User')
    law_firm = db.relationship('LawFirm')
    messages = db.relationship(
        'KnowledgeChatHistory',
        back_populates='chat_session',
        cascade='all, delete-orphan'
    )

    def __repr__(self):
        return f'<KnowledgeChatSession {self.id}>'


class CasesKnowledgeBase(db.Model):
    """Tabela cases_knowledge_base - Base de conhecimento geral para casos (não específica de um caso)"""
    __tablename__ = 'cases_knowledge_base'
    
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)
    
    # Informações do arquivo
    original_filename = db.Column(db.String(255), nullable=False)
    file_path = db.Column(db.String(500), nullable=False)
    file_size = db.Column(db.Integer)  # Tamanho em bytes
    file_type = db.Column(db.String(50))  # PDF, DOCX, TXT, etc.
    
    # Descrição e categorização
    description = db.Column(db.Text)
    category = db.Column(db.String(100))  # Jurisprudência, Legislação, Modelos, etc.
    tags = db.Column(db.String(500))  # Tags separadas por vírgula
    
    # Status
    is_active = db.Column(db.Boolean, default=True)
    
    # Auditoria
    uploaded_at = db.Column(db.DateTime, default=datetime.now)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)
    
    # Relacionamentos
    user = db.relationship('User')
    law_firm = db.relationship('LawFirm')
    
    def __repr__(self):
        return f'<CasesKnowledgeBase {self.original_filename}>'


class CaseTemplate(db.Model):
    """Tabela case_templates - Templates de documentos para geração de casos"""
    __tablename__ = 'case_templates'
    
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)
    
    # Informações do template
    template_name = db.Column(db.String(255), nullable=False)  # Nome do arquivo (ex: "Peticao Inicial.docx")
    resumo_curto = db.Column(db.Text, nullable=False)  # Descrição breve do template
    categoria = db.Column(db.String(150), nullable=False, index=True)  # Categoria do erro/situação
    
    # Arquivo do template
    original_filename = db.Column(db.String(255), nullable=False)
    file_path = db.Column(db.String(500), nullable=False)
    file_size = db.Column(db.Integer)  # Tamanho em bytes
    file_type = db.Column(db.String(50))  # DOCX, PDF, etc.
    
    # Status e controle
    is_active = db.Column(db.Boolean, default=True)  # Se pode ser usado
    status = db.Column(db.String(30), default='available')  # available, draft, archived
    
    # Metadata adicional
    tags = db.Column(db.String(500))  # Tags separadas por vírgula
    usage_count = db.Column(db.Integer, default=0)  # Quantas vezes foi usado
    
    # Auditoria
    uploaded_at = db.Column(db.DateTime, default=datetime.now, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)
    last_used_at = db.Column(db.DateTime)  # Última vez que foi usado
    
    # Relacionamentos
    user = db.relationship('User')
    law_firm = db.relationship('LawFirm')
    
    def __repr__(self):
        return f'<CaseTemplate {self.template_name}>'


class CaseActivity(db.Model):
    """Tabela case_activities - Registro de todas as ações e alterações em um caso"""
    __tablename__ = 'case_activities'
    
    id = db.Column(db.Integer, primary_key=True)
    case_id = db.Column(db.Integer, db.ForeignKey('cases.id'), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    activity_type = db.Column(db.String(50), nullable=False)  # 'comment', 'status_change', 'document_added', etc
    title = db.Column(db.String(255), nullable=False)
    description = db.Column(db.Text)
    related_id = db.Column(db.Integer)  # ID do documento, benefício, comentário, etc
    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)
    
    # Relacionamentos
    case = db.relationship('Case', backref='activities')
    user = db.relationship('User', backref='activities')
    
    def __repr__(self):
        return f'<CaseActivity {self.activity_type}>'


class CaseComment(db.Model):
    """Tabela case_comments - Comentários e discussões internas sobre casos"""
    __tablename__ = 'case_comments'
    
    id = db.Column(db.Integer, primary_key=True)
    case_id = db.Column(db.Integer, db.ForeignKey('cases.id'), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    comment_type = db.Column(db.String(50), default='internal')  # 'internal', 'external', 'note'
    title = db.Column(db.String(255))
    content = db.Column(db.Text, nullable=False)
    
    # Thread (respostas)
    parent_comment_id = db.Column(db.Integer, db.ForeignKey('case_comments.id'), index=True)
    replies = db.relationship('CaseComment', remote_side=[id], backref='parent')
    
    # Status
    is_pinned = db.Column(db.Boolean, default=False)
    is_resolved = db.Column(db.Boolean, default=False)
    resolved_by_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    resolved_at = db.Column(db.DateTime)
    
    # Mentions (JSON array de user_ids)
    mentions = db.Column(db.JSON, default=list)
    
    # Timestamps
    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)
    
    # Relacionamentos
    case = db.relationship('Case', backref='comments')
    user = db.relationship('User', backref='comments', foreign_keys=[user_id])
    resolved_by = db.relationship('User', foreign_keys=[resolved_by_id])
    
    def __repr__(self):
        return f'<CaseComment {self.id}>'


class JudicialPhase(db.Model):
    """Tabela judicial_phases - Fases processuais configuráveis por escritório."""
    __tablename__ = 'judicial_phases'
    __table_args__ = (
        db.UniqueConstraint('law_firm_id', 'key', name='uq_judicial_phases_law_firm_key'),
    )

    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)

    key = db.Column(db.String(100), nullable=False, index=True)
    name = db.Column(db.String(255), nullable=False)
    display_order = db.Column(db.Integer, default=0)
    is_active = db.Column(db.Boolean, default=True)

    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)

    law_firm = db.relationship('LawFirm')
    document_types = db.relationship(
        'JudicialDocumentType',
        back_populates='phase',
        cascade='all, delete-orphan'
    )
    process_phase_history = db.relationship(
        'JudicialProcessPhaseHistory',
        back_populates='phase'
    )

    def __repr__(self):
        return f'<JudicialPhase {self.key}>'


class JudicialDocumentType(db.Model):
    """Tabela judicial_document_types - Tipos documentais vinculados a fases processuais."""
    __tablename__ = 'judicial_document_types'
    __table_args__ = (
        db.UniqueConstraint('law_firm_id', 'key', name='uq_judicial_document_types_law_firm_key'),
    )

    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)
    phase_id = db.Column(db.Integer, db.ForeignKey('judicial_phases.id'), nullable=False, index=True)

    key = db.Column(db.String(120), nullable=False, index=True)
    name = db.Column(db.String(255), nullable=False)
    is_active = db.Column(db.Boolean, default=True)
    display_order = db.Column(db.Integer, default=0)

    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)

    law_firm = db.relationship('LawFirm')
    phase = db.relationship('JudicialPhase', back_populates='document_types')

    def __repr__(self):
        return f'<JudicialDocumentType {self.key}>'


class JudicialLegalThesis(db.Model):
    """Tabela judicial_legal_theses - Teses jurídicas configuráveis por escritório."""
    __tablename__ = 'judicial_legal_theses'
    __table_args__ = (
        db.UniqueConstraint('law_firm_id', 'key', name='uq_judicial_legal_theses_law_firm_key'),
        db.UniqueConstraint('law_firm_id', 'code', name='uq_judicial_legal_theses_firm_code'),
    )

    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)

    key = db.Column(db.String(120), nullable=False, index=True)
    name = db.Column(db.String(255), nullable=False)
    description = db.Column(db.Text)
    is_active = db.Column(db.Boolean, default=True)

    # Catálogo do escritório (PRC-23): código fixo (T-FAP-001), área e junção.
    # Área NULL = FAP: as teses cadastradas antes eram todas de benefício.
    code = db.Column(db.String(20))
    area = db.Column(db.String(30))
    merged_into_id = db.Column(db.Integer, db.ForeignKey('judicial_legal_theses.id'), index=True)

    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)

    AREA_FAP = 'FAP'
    AREAS = ('FAP', 'Processual', 'Tributário', 'Trabalhista', 'Previdenciário')

    @classmethod
    def filtro_de_beneficio(cls):
        """Teses que se atribuem a um benefício (área FAP ou sem área).

        As processuais e tributárias do catálogo são teses da decisão, não do
        benefício: ficam fora do seletor do benefício e do extrator."""
        return db.or_(cls.area.is_(None), cls.area == cls.AREA_FAP)

    @property
    def is_benefit_thesis(self) -> bool:
        return self.area in (None, '', self.AREA_FAP)

    law_firm = db.relationship('LawFirm')
    merged_into = db.relationship('JudicialLegalThesis', remote_side=[id])
    benefits = db.relationship(
        'JudicialProcessBenefit',
        secondary=judicial_process_benefit_legal_theses,
        back_populates='legal_theses'
    )
    benefit_contestation_analyses = db.relationship(
        'JudicialProcessBenefitThesisContestation',
        back_populates='legal_thesis',
        cascade='all, delete-orphan'
    )

    def __repr__(self):
        return f'<JudicialLegalThesis {self.key}>'


class JudicialProcess(db.Model):
    """Tabela judicial_processes - Painel centralizado de processos judiciais"""
    __tablename__ = 'judicial_processes'
    
    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    case_id = db.Column(db.Integer, db.ForeignKey('cases.id'), index=True)  # Opcional - pode não ter caso criado
    court_id = db.Column(db.Integer, db.ForeignKey('courts.id'), index=True)
    plaintiff_client_id = db.Column(db.Integer, db.ForeignKey('clients.id'), index=True)
    defendant_id = db.Column(db.Integer, db.ForeignKey('judicial_defendants.id'), index=True)
    responsible_user_id = db.Column(db.Integer, db.ForeignKey('users.id'), index=True)  # Advogado responsável
    
    # Identificação do processo (CNJ format: NNNNNNN-DD.AAAA.J.TR.OOOO)
    process_number = db.Column(db.String(25), nullable=True, index=True)
    
    # Informações do processo
    title = db.Column(db.String(255))
    description = db.Column(db.Text)
    
    # Status
    status = db.Column(db.String(50), default='ativo')  # ativo, suspenso, encerrado, aguardando

    # Origem do cadastro: 'manual' ou 'comunica_auto' (descoberto pelo Monitoramento de Processos)
    origin = db.Column(db.String(20), default='manual', nullable=False)
    # Triagem de processos descobertos: confirmed | pending_review | ignored
    discovery_status = db.Column(db.String(20), default='confirmed', nullable=False, index=True)

    # Dados do processo (preenchidos por DataJud ou manualmente)
    judge_name = db.Column(db.String(255))
    tribunal = db.Column(db.String(255))
    section = db.Column(db.String(100))
    origin_unit = db.Column(db.String(255))
    case_value = db.Column(db.Numeric(15, 2))
    filing_date = db.Column(db.Date)
    last_update = db.Column(db.DateTime)  # Última atualização de dados do processo

    # Dados extraídos automaticamente pela IA
    process_class = db.Column(db.String(255))  # Classe processual
    valor_causa_texto = db.Column(db.String(100))  # Valor da causa (texto original)
    assuntos = db.Column(db.JSON)  # Lista de assuntos
    segredo_justica = db.Column(db.Boolean)  # Segredo de justiça
    justica_gratuita = db.Column(db.Boolean)  # Justiça gratuita requerida/deferida
    liminar_tutela = db.Column(db.Boolean)  # Pedido de liminar ou tutela antecipada

    # Notas internas
    internal_notes = db.Column(db.Text)
    
    # Auditoria
    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)
    
    # Relacionamentos
    law_firm = db.relationship('LawFirm')
    user = db.relationship('User', foreign_keys=[user_id])
    responsible_user = db.relationship('User', foreign_keys=[responsible_user_id])
    case = db.relationship('Case', backref='judicial_processes')
    court = db.relationship('Court')
    plaintiff_client = db.relationship('Client', back_populates='judicial_processes_as_plaintiff')
    defendant = db.relationship('JudicialDefendant', back_populates='judicial_processes')
    notes = db.relationship('JudicialProcessNote', back_populates='process', cascade='all, delete-orphan')
    events = db.relationship('JudicialEvent', back_populates='process', cascade='all, delete-orphan')
    benefits = db.relationship('JudicialProcessBenefit', back_populates='process', cascade='all, delete-orphan')
    cited_benefits = db.relationship('JudicialProcessCitedBenefit', back_populates='process', cascade='all, delete-orphan')
    phase_history = db.relationship(
        'JudicialProcessPhaseHistory',
        back_populates='process',
        cascade='all, delete-orphan',
        order_by='JudicialProcessPhaseHistory.occurred_at.desc()'
    )
    attachments = db.relationship(
        'JudicialProcessAttachment',
        back_populates='process',
        cascade='all, delete-orphan',
        order_by='JudicialProcessAttachment.created_at.desc()'
    )
    sentence_analyses = db.relationship('JudicialSentenceAnalysis', 
                                       primaryjoin='JudicialProcess.process_number==foreign(JudicialSentenceAnalysis.process_number)',
                                       foreign_keys='[JudicialSentenceAnalysis.process_number]',
                                       viewonly=True)

    @property
    def tribunal_name(self):
        if self.court and self.court.orgao_julgador:
            return self.court.orgao_julgador
        # Saneia lixo de importações antigas ("None"/"null" como string)
        value = (self.tribunal or '').strip()
        if value and value.lower() not in ('none', 'null'):
            return value
        # Fallback: a sigla é derivável do próprio número CNJ (segmento J.TR)
        from app.utils.cnj import tribunal_sigla_from_cnj
        return tribunal_sigla_from_cnj(self.process_number)
    
    def __repr__(self):
        return f'<JudicialProcess {self.process_number}>'


class JudicialProcessNote(db.Model):
    """Tabela judicial_process_notes - Notas e comentários vinculados ao processo judicial."""
    __tablename__ = 'judicial_process_notes'

    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)
    process_id = db.Column(db.Integer, db.ForeignKey('judicial_processes.id'), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)

    content = db.Column(db.Text, nullable=False)

    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)

    law_firm = db.relationship('LawFirm')
    process = db.relationship('JudicialProcess', back_populates='notes')
    user = db.relationship('User')

    def __repr__(self):
        return f'<JudicialProcessNote {self.id} - Process {self.process_id}>'


class JudicialEvent(db.Model):
    """Tabela judicial_events - Eventos processuais agregadores de movimentações e documentos.

    Exemplos de evento:
    - petição inicial protocolada
    - contestação apresentada
    - sentença proferida
    - apelação interposta
    - audiência realizada
    - documento juntado
    """
    __tablename__ = 'judicial_events'

    id = db.Column(db.Integer, primary_key=True)
    process_id = db.Column(db.Integer, db.ForeignKey('judicial_processes.id'), nullable=False, index=True)

    # Tipo do evento (slug): peticao_inicial, contestacao, sentenca, apelacao, etc.
    type = db.Column(db.String(100), nullable=False)

    # Fase do processo: inicio_processo, defesa_reu, julgamento, recursos, execucao
    phase = db.Column(db.String(100), nullable=False)

    description = db.Column(db.Text)
    event_date = db.Column(db.DateTime, nullable=False, index=True)
    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False)

    # Relacionamentos
    process = db.relationship('JudicialProcess', back_populates='events')
    movements = db.relationship('JudicialMovement', back_populates='event', cascade='all, delete-orphan')
    documents = db.relationship('JudicialDocument', back_populates='event', cascade='all, delete-orphan')
    phase_history_entries = db.relationship('JudicialProcessPhaseHistory', back_populates='source_event')

    def __repr__(self):
        return f'<JudicialEvent {self.type} - Process {self.process_id}>'


class JudicialProcessPhaseHistory(db.Model):
    """Tabela judicial_process_phase_history - Histórico de fases do processo judicial."""
    __tablename__ = 'judicial_process_phase_history'
    __table_args__ = (
        db.Index('ix_jpph_process_occurred_at', 'process_id', 'occurred_at'),
    )

    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)
    process_id = db.Column(db.Integer, db.ForeignKey('judicial_processes.id'), nullable=False, index=True)
    phase_id = db.Column(db.Integer, db.ForeignKey('judicial_phases.id'), nullable=False, index=True)
    source_event_id = db.Column(db.Integer, db.ForeignKey('judicial_events.id'), index=True)
    entered_by_user_id = db.Column(db.Integer, db.ForeignKey('users.id'), index=True)

    occurred_at = db.Column(db.DateTime, nullable=False, index=True)
    recorded_at = db.Column(db.DateTime)

    judge_name_snapshot = db.Column(db.String(255))
    tribunal_snapshot = db.Column(db.String(255))
    section_snapshot = db.Column(db.String(100))
    origin_unit_snapshot = db.Column(db.String(255))
    location_text = db.Column(db.String(255))

    notes = db.Column(db.Text)
    metadata_payload = db.Column(db.JSON)

    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)

    law_firm = db.relationship('LawFirm')
    process = db.relationship('JudicialProcess', back_populates='phase_history')
    phase = db.relationship('JudicialPhase', back_populates='process_phase_history')
    source_event = db.relationship('JudicialEvent', back_populates='phase_history_entries')
    entered_by_user = db.relationship('User', foreign_keys=[entered_by_user_id])

    def __repr__(self):
        return f'<JudicialProcessPhaseHistory Process {self.process_id} Phase {self.phase_id}>'


class JudicialMovement(db.Model):
    """Tabela judicial_movements - Movimentações cronológicas (timeline) de um evento processual."""
    __tablename__ = 'judicial_movements'

    id = db.Column(db.Integer, primary_key=True)
    process_id = db.Column(db.Integer, db.ForeignKey('judicial_processes.id'), nullable=False, index=True)
    event_id = db.Column(db.Integer, db.ForeignKey('judicial_events.id'), nullable=False, index=True)

    title = db.Column(db.String(255), nullable=False)
    movement_date = db.Column(db.DateTime, nullable=False, index=True)
    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False)

    # Relacionamentos
    process = db.relationship('JudicialProcess')
    event = db.relationship('JudicialEvent', back_populates='movements')

    def __repr__(self):
        return f'<JudicialMovement {self.title} - Event {self.event_id}>'


class JudicialDocument(db.Model):
    """Tabela judicial_documents - Documentos anexados a um evento processual.

    O documento pode opcionalmente referenciar um item já existente em KnowledgeBase.
    """
    __tablename__ = 'judicial_documents'
    __table_args__ = (
        db.UniqueConstraint('process_id', 'file_hash', name='uq_judicial_documents_process_file_hash'),
    )

    id = db.Column(db.Integer, primary_key=True)
    process_id = db.Column(db.Integer, db.ForeignKey('judicial_processes.id'), nullable=False, index=True)
    # event_id/type são opcionais: documento enviado sem tipo definido tem o
    # tipo detectado pela IA no processamento (resolve_type_and_phase).
    event_id = db.Column(db.Integer, db.ForeignKey('judicial_events.id'), nullable=True, index=True)
    knowledge_base_id = db.Column(db.Integer, db.ForeignKey('knowledge_base.id'), index=True)

    type = db.Column(db.String(100), nullable=True)
    file_name = db.Column(db.String(255), nullable=False)
    file_path = db.Column(db.String(500), nullable=False)
    file_hash = db.Column(db.String(64), index=True)
    event_identifier = db.Column(db.String(50), index=True)
    uploaded_by = db.Column(db.Integer, db.ForeignKey('users.id'), index=True)
    status = db.Column(db.String(20), default='pending', nullable=False, index=True)
    error_message = db.Column(db.Text)
    processed_at = db.Column(db.DateTime)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)
    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False)

    # Relacionamentos
    process = db.relationship('JudicialProcess')
    event = db.relationship('JudicialEvent', back_populates='documents')
    knowledge_base = db.relationship('KnowledgeBase')
    uploader = db.relationship('User', foreign_keys=[uploaded_by])

    def __repr__(self):
        return f'<JudicialDocument {self.file_name} - Event {self.event_id}>'


class JudicialDocumentSummary(db.Model):
    """Tabela judicial_document_summaries - Resumos de documentos judiciais por IA."""
    __tablename__ = 'judicial_document_summaries'

    id = db.Column(db.Integer, primary_key=True)
    judicial_document_id = db.Column(
        db.Integer,
        db.ForeignKey('judicial_documents.id'),
        nullable=False,
        index=True,
        unique=True,
    )
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)

    summary_text = db.Column(db.Text)
    summary_payload = db.Column(db.JSON)

    status = db.Column(db.String(20), default='pending', nullable=False, index=True)
    error_message = db.Column(db.Text)
    processed_at = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)

    judicial_document = db.relationship('JudicialDocument')
    law_firm = db.relationship('LawFirm')

    def __repr__(self):
        return f'<JudicialDocumentSummary {self.judicial_document_id}>'


class JudicialProcessAttachment(db.Model):
    """Tabela judicial_process_attachments - Anexos auxiliares de um processo judicial."""
    __tablename__ = 'judicial_process_attachments'
    __table_args__ = (
        db.Index('ix_jpa_process_created_at', 'process_id', 'created_at'),
    )

    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)
    process_id = db.Column(db.Integer, db.ForeignKey('judicial_processes.id'), nullable=False, index=True)
    uploaded_by_user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)

    original_filename = db.Column(db.String(255), nullable=False)
    file_path = db.Column(db.String(500), nullable=False)
    file_size = db.Column(db.Integer)
    file_type = db.Column(db.String(50))
    description = db.Column(db.Text)
    is_active = db.Column(db.Boolean, default=True, nullable=False, index=True)

    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)

    law_firm = db.relationship('LawFirm')
    process = db.relationship('JudicialProcess', back_populates='attachments')
    uploaded_by_user = db.relationship('User', foreign_keys=[uploaded_by_user_id])
    benefits = db.relationship(
        'JudicialProcessBenefit',
        secondary=judicial_process_attachment_benefits,
        back_populates='attachments',
        order_by='JudicialProcessBenefit.benefit_number.asc()'
    )

    def __repr__(self):
        return f'<JudicialProcessAttachment {self.original_filename} - Process {self.process_id}>'


class JudicialProcessBenefit(db.Model):
    """Tabela judicial_process_benefits - Benefícios vinculados ao processo judicial."""
    __tablename__ = 'judicial_process_benefits'
    __table_args__ = (
        db.UniqueConstraint('process_id', 'benefit_number', name='uq_judicial_process_benefit_process_number'),
    )

    id = db.Column(db.Integer, primary_key=True)
    process_id = db.Column(db.Integer, db.ForeignKey('judicial_processes.id'), nullable=False, index=True)

    benefit_number = db.Column(db.String(50), nullable=False, index=True)
    nit_number = db.Column(db.String(50), index=True)
    insured_name = db.Column(db.String(255))
    benefit_type = db.Column(db.String(20), index=True)
    fap_vigencia_year = db.Column(db.String(10), index=True)
    request_type = db.Column(db.String(20), index=True)  # exclusao, inclusao, revisao
    legal_thesis_id = db.Column(db.Integer, db.ForeignKey('judicial_legal_theses.id'), index=True)

    legal_thesis = db.Column(db.Text)
    pfn_technical_note = db.Column(db.Text)
    first_instance_decision = db.Column(db.Text)
    second_instance_decision = db.Column(db.Text)
    third_instance_decision = db.Column(db.Text)

    # Campos específicos da análise de contestação da União (impugnação),
    # separados das decisões por instância judicial.
    contestation_decision = db.Column(db.Text)
    contestation_status = db.Column(db.String(40), index=True)
    contestation_status_label = db.Column(db.String(120))
    contestation_fundamento_uniao = db.Column(db.Text)
    contestation_efeito_fap = db.Column(db.Text)
    contestation_trecho_detectado = db.Column(db.Text)
    contestation_trecho_completo = db.Column(db.Text)
    contestation_resultado_tecnico_json = db.Column(db.Text)

    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)

    process = db.relationship('JudicialProcess', back_populates='benefits')
    legal_theses = db.relationship(
        'JudicialLegalThesis',
        secondary=judicial_process_benefit_legal_theses,
        back_populates='benefits',
        order_by='JudicialLegalThesis.name.asc()'
    )
    thesis_contestations = db.relationship(
        'JudicialProcessBenefitThesisContestation',
        back_populates='process_benefit',
        cascade='all, delete-orphan'
    )
    attachments = db.relationship(
        'JudicialProcessAttachment',
        secondary=judicial_process_attachment_benefits,
        back_populates='benefits'
    )

    def __repr__(self):
        return f'<JudicialProcessBenefit {self.benefit_number} - Process {self.process_id}>'


class JudicialProcessBenefitThesisContestation(db.Model):
    """Análise da contestação da União por vínculo benefício+tese."""
    __tablename__ = 'judicial_process_benefit_thesis_contestations'
    __table_args__ = (
        db.UniqueConstraint(
            'process_benefit_id',
            'legal_thesis_id',
            name='uq_jpbtc_benefit_thesis'
        ),
        db.Index('ix_jpbtc_process', 'process_id'),
        db.Index('ix_jpbtc_law_firm', 'law_firm_id'),
        db.Index('ix_jpbtc_status', 'contestation_status'),
    )

    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)
    process_id = db.Column(db.Integer, db.ForeignKey('judicial_processes.id'), nullable=False, index=True)
    process_benefit_id = db.Column(db.Integer, db.ForeignKey('judicial_process_benefits.id'), nullable=False, index=True)
    legal_thesis_id = db.Column(db.Integer, db.ForeignKey('judicial_legal_theses.id'), index=True)

    contestation_decision = db.Column(db.Text)
    contestation_status = db.Column(db.String(40), index=True)
    contestation_status_label = db.Column(db.String(120))
    contestation_fundamento_uniao = db.Column(db.Text)
    contestation_efeito_fap = db.Column(db.Text)
    contestation_trecho_detectado = db.Column(db.Text)
    contestation_trecho_completo = db.Column(db.Text)
    contestation_resultado_tecnico_json = db.Column(db.Text)

    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)

    law_firm = db.relationship('LawFirm')
    process = db.relationship('JudicialProcess')
    process_benefit = db.relationship('JudicialProcessBenefit', back_populates='thesis_contestations')
    legal_thesis = db.relationship('JudicialLegalThesis', back_populates='benefit_contestation_analyses')

    def __repr__(self):
        return f'<JudicialProcessBenefitThesisContestation {self.process_benefit_id}:{self.legal_thesis_id}>'


class FapContestationJudgmentReport(db.Model):
    """Tabela fap_contestation_judgment_reports - Uploads do relatório de julgamento de contestação do FAP."""
    __tablename__ = 'fap_contestation_judgment_reports'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)

    original_filename = db.Column(db.String(255), nullable=False)
    file_path = db.Column(db.String(500), nullable=False)
    file_size = db.Column(db.Integer)
    file_type = db.Column(db.String(50))
    knowledge_base_id = db.Column(db.Integer, db.ForeignKey('knowledge_base.id'), index=True)

    status = db.Column(db.String(20), default='pending', index=True)  # pending, queued, processing, completed, error
    error_message = db.Column(db.Text)
    processed_at = db.Column(db.DateTime)
    imported_benefits_count = db.Column(db.Integer, default=0)

    uploaded_at = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)

    user = db.relationship('User')
    law_firm = db.relationship('LawFirm')
    knowledge_base = db.relationship('KnowledgeBase')
    benefit_file_history = db.relationship(
        'BenefitFapSourceHistory',
        back_populates='report',
        cascade='all, delete-orphan'
    )
    cat_records = db.relationship(
        'FapContestationCat',
        back_populates='report',
        cascade='all, delete-orphan'
    )
    payroll_mass_records = db.relationship(
        'FapContestationPayrollMass',
        back_populates='report',
        cascade='all, delete-orphan'
    )
    employment_link_records = db.relationship(
        'FapContestationEmploymentLink',
        back_populates='report',
        cascade='all, delete-orphan'
    )
    turnover_rate_records = db.relationship(
        'FapContestationTurnoverRate',
        back_populates='report',
        cascade='all, delete-orphan'
    )

    def __repr__(self):
        return f'<FapContestationJudgmentReport {self.original_filename}>'


class FapVigenciaCnpj(db.Model):
    """Vigências FAP por CNPJ para agrupamento de benefícios e CATs."""
    __tablename__ = 'fap_vigencia_cnpjs'
    __table_args__ = (
        db.UniqueConstraint('law_firm_id', 'employer_cnpj', 'vigencia_year', name='uq_bfvc_law_firm_cnpj_vigencia'),
    )

    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)
    employer_cnpj = db.Column(db.String(20), nullable=False, index=True)
    vigencia_year = db.Column(db.String(10), nullable=False, index=True)

    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)

    law_firm = db.relationship('LawFirm')
    benefits = db.relationship('Benefit', back_populates='fap_vigencia_cnpj')

    def __repr__(self):
        return f'<FapVigenciaCnpj {self.employer_cnpj} {self.vigencia_year}>'


class Benefit(db.Model):
    """Tabela benefits - Centralized benefit registry from all sources.

    This is the single source of truth for benefit and insured-person data,
    independent of the originating workflow (FAP cases, judicial processes, etc.).
    No relationships to other benefit tables.
    """
    __tablename__ = 'benefits'
    __table_args__ = (
        db.Index('ix_benefits_law_firm_benefit_number', 'law_firm_id', 'benefit_number'),
        # Agregações do dashboard (contagem por status/categoria). Sem o índice
        # composto o MySQL filtra por law_firm_id e agrupa com "Using temporary",
        # lendo as linhas inteiras — e cada linha carrega 11 colunas longtext.
        # Com ele o GROUP BY é resolvido só no índice.
        db.Index('ix_benefits_law_firm_first_instance_status',
                 'law_firm_id', 'first_instance_status'),
        db.Index('ix_benefits_law_firm_second_instance_status',
                 'law_firm_id', 'second_instance_status'),
        db.Index('ix_benefits_law_firm_contestation_topic',
                 'law_firm_id', 'fap_contestation_topic'),
    )

    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)

    # Optional link to the firm's client (employer that is contesting the benefit)
    client_id = db.Column(db.Integer, db.ForeignKey('clients.id'), index=True)
    fap_vigencia_cnpj_id = db.Column(db.Integer, db.ForeignKey('fap_vigencia_cnpjs.id'), index=True)

    # Benefit identification
    benefit_number = db.Column(db.String(50), nullable=False, index=True)
    benefit_type = db.Column(db.String(20), index=True)  # B91, B94, etc.

    # Insured person data
    insured_name = db.Column(db.String(255))
    insured_nit = db.Column(db.String(50), index=True)
    insured_cpf = db.Column(db.String(20), index=True)
    insured_date_of_birth = db.Column(db.Date)

    # Employer / company data
    employer_cnpj = db.Column(db.String(20), index=True)
    employer_name = db.Column(db.String(255))

    # Benefit period
    benefit_start_date = db.Column(db.Date)   # DIB
    benefit_end_date = db.Column(db.Date)     # DCB

    # Financial
    initial_monthly_benefit = db.Column(db.Numeric(15, 2))  # RMI - Renda Mensal Inicial
    total_paid = db.Column(db.Numeric(15, 2))               # Total Pago pelo INSS

    # Accident data
    accident_date = db.Column(db.Date)
    accident_company_name = db.Column(db.String(255))
    accident_summary = db.Column(db.Text)

    # Official report numbers
    cat_number = db.Column(db.String(100))   # Comunicação de Acidente de Trabalho
    bo_number = db.Column(db.String(100))    # Boletim de Ocorrência

    # FAP-specific data
    fap_vigencia_years = db.Column(db.String(500))  # comma-separated, e.g. "2019,2020,2021"
    request_type = db.Column(db.String(20), index=True)  # exclusao, inclusao, revisao

    # General notes
    notes = db.Column(db.Text(16777215))  # MEDIUMTEXT — acumula histórico de múltiplas instâncias
    first_instance_status = db.Column(db.String(30), index=True)
    first_instance_status_raw = db.Column(db.String(255))
    first_instance_justification = db.Column(db.Text(16777215))
    first_instance_opinion = db.Column(db.Text(16777215))
    second_instance_status = db.Column(db.String(30), index=True)
    second_instance_status_raw = db.Column(db.String(255))
    second_instance_justification = db.Column(db.Text(16777215))
    second_instance_opinion = db.Column(db.Text(16777215))
    # Mantém compatibilidade com o campo legado (primeira categoria).
    fap_contestation_topic = db.Column(db.String(120), index=True)
    # Armazena todas as categorias do benefício em JSON (lista de strings).
    fap_contestation_topics_json = db.Column(db.Text)
    justification = db.Column(db.Text(16777215))
    status = db.Column(db.String(30), default='pending', index=True)
    opinion = db.Column(db.Text(16777215))

    # Audit
    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)

    # Relationships
    law_firm = db.relationship('LawFirm')
    client = db.relationship('Client')
    fap_vigencia_cnpj = db.relationship('FapVigenciaCnpj', back_populates='benefits')
    fap_source_history = db.relationship(
        'BenefitFapSourceHistory',
        back_populates='benefit',
        cascade='all, delete-orphan',
        order_by='BenefitFapSourceHistory.updated_at.desc()'
    )
    manual_history = db.relationship(
        'BenefitManualHistory',
        back_populates='benefit',
        cascade='all, delete-orphan',
        order_by='BenefitManualHistory.created_at.desc()'
    )
    contestation_decisions = db.relationship(
        'BenefitContestationDecision',
        back_populates='benefit',
        cascade='all, delete-orphan',
        order_by='BenefitContestationDecision.instancia, BenefitContestationDecision.sequence',
    )

    def __repr__(self):
        return f'<Benefit {self.benefit_number}>'


class BenefitContestationDecision(db.Model):
    """Uma análise/insumo de contestação FAP de um benefício.

    Um mesmo benefício (NB) pode ser analisado várias vezes no relatório —
    uma vez por insumo do cálculo do FAP (ex.: CAT e 'Nexo Técnico sem CAT'),
    cada uma com justificativa, parecer e status próprios, na mesma instância.
    Esta tabela guarda cada análise separadamente; os campos planos em `benefits`
    permanecem como espelho da análise principal (sequence=0) de cada instância.
    """
    __tablename__ = 'benefit_contestation_decisions'
    __table_args__ = (
        db.UniqueConstraint(
            'law_firm_id', 'benefit_id', 'fingerprint',
            name='uq_benefit_decision_fingerprint',
        ),
        db.Index(
            'ix_benefit_decisions_lookup',
            'law_firm_id', 'benefit_id', 'instancia', 'sequence',
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)
    benefit_id = db.Column(db.Integer, db.ForeignKey('benefits.id'), nullable=False, index=True)
    report_id = db.Column(
        db.Integer, db.ForeignKey('fap_contestation_judgment_reports.id'), index=True
    )

    instancia = db.Column(db.SmallInteger, nullable=False)  # 1 ou 2
    sequence = db.Column(db.Integer, nullable=False, default=0)

    status = db.Column(db.String(30), index=True)
    status_raw = db.Column(db.String(255))
    justification = db.Column(db.Text(16777215))
    opinion = db.Column(db.Text(16777215))

    source_page = db.Column(db.Integer)  # best-effort; pode ser NULL
    fingerprint = db.Column(db.String(64), nullable=False)
    fap_contestation_topics_json = db.Column(db.Text)

    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)

    benefit = db.relationship('Benefit', back_populates='contestation_decisions')

    def __repr__(self):
        return f'<BenefitContestationDecision benefit={self.benefit_id} inst={self.instancia} seq={self.sequence}>'


class BenefitFapSourceHistory(db.Model):
    """Histórico de arquivos FAP que adicionaram/alteraram um benefício."""
    __tablename__ = 'benefit_fap_source_history'
    __table_args__ = (
        db.UniqueConstraint('benefit_id', 'report_id', name='uq_bfsh_benefit_report'),
    )

    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)
    benefit_id = db.Column(db.Integer, db.ForeignKey('benefits.id'), nullable=False, index=True)
    report_id = db.Column(
        db.Integer,
        db.ForeignKey('fap_contestation_judgment_reports.id', ondelete='CASCADE'),
        nullable=False,
        index=True,
    )
    knowledge_base_id = db.Column(db.Integer, db.ForeignKey('knowledge_base.id'), index=True)

    action = db.Column(db.String(20), nullable=False, default='updated', index=True)  # added | updated
    transmission_datetime = db.Column(db.DateTime, index=True)
    publication_datetime = db.Column(db.DateTime, index=True)

    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)

    law_firm = db.relationship('LawFirm')
    benefit = db.relationship('Benefit', back_populates='fap_source_history')
    report = db.relationship('FapContestationJudgmentReport', back_populates='benefit_file_history')
    knowledge_base = db.relationship('KnowledgeBase')

    def __repr__(self):
        return f'<BenefitFapSourceHistory benefit={self.benefit_id} report={self.report_id}>'


class BenefitManualHistory(db.Model):
    """Histórico manual de alterações do benefício realizadas por usuários."""
    __tablename__ = 'benefit_manual_history'

    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)
    benefit_id = db.Column(db.Integer, db.ForeignKey('benefits.id'), nullable=False, index=True)
    vigencia_id = db.Column(db.Integer, db.ForeignKey('fap_vigencia_cnpjs.id'), index=True)
    performed_by_user_id = db.Column(db.Integer, db.ForeignKey('users.id'), index=True)

    action = db.Column(db.String(60), nullable=False, default='mark_first_instance_deferred', index=True)
    old_first_instance_status = db.Column(db.String(30), index=True)
    new_first_instance_status = db.Column(db.String(30), nullable=False, index=True)
    notes = db.Column(db.Text)

    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)

    law_firm = db.relationship('LawFirm')
    benefit = db.relationship('Benefit', back_populates='manual_history')
    vigencia = db.relationship('FapVigenciaCnpj')
    performed_by_user = db.relationship('User')

    def __repr__(self):
        return f'<BenefitManualHistory benefit={self.benefit_id} action={self.action}>'


class FapContestationCat(db.Model):
    """Tabela fap_contestation_cats - CATs (Comunicação de Acidente de Trabalho) extraídas dos relatórios de contestação."""
    __tablename__ = 'fap_contestation_cats'
    __table_args__ = (
        db.UniqueConstraint('law_firm_id', 'report_id', 'cat_number', name='uq_cat_law_firm_report_cat'),
    )

    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)
    report_id = db.Column(
        db.Integer,
        db.ForeignKey('fap_contestation_judgment_reports.id', ondelete='CASCADE'),
        nullable=False,
        index=True,
    )

    # Vínculo com vigência FAP
    vigencia_id = db.Column(db.Integer, db.ForeignKey('fap_vigencia_cnpjs.id'), index=True)
    vigencia_year = db.Column(db.String(10), index=True)

    # CAT identification
    cat_number = db.Column(db.String(50), nullable=False, index=True)

    # Employer data
    employer_cnpj = db.Column(db.String(20), index=True)           # CNPJ constante na CAT
    employer_cnpj_assigned = db.Column(db.String(20), index=True)  # CNPJ do Empregador Atribuído
    employer_name = db.Column(db.String(255))

    # Insured person data
    insured_nit = db.Column(db.String(50), index=True)
    insured_date_of_birth = db.Column(db.Date)
    insured_death_date = db.Column(db.Date)

    # Accident / CAT dates
    accident_date = db.Column(db.Date)
    cat_registration_date = db.Column(db.Date)
    cat_block = db.Column(db.String(20))  # Bloqueio (Sim/Não)

    # Administrative decisions
    first_instance_status = db.Column(db.String(30), index=True)
    first_instance_status_raw = db.Column(db.String(255))
    first_instance_justification = db.Column(db.Text)
    first_instance_opinion = db.Column(db.Text)
    second_instance_status = db.Column(db.String(30), index=True)
    second_instance_status_raw = db.Column(db.String(255))
    second_instance_justification = db.Column(db.Text)
    second_instance_opinion = db.Column(db.Text)
    status = db.Column(db.String(30), default='pending', index=True)
    justification = db.Column(db.Text)
    opinion = db.Column(db.Text)
    notes = db.Column(db.Text)

    # Audit
    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)

    # Relationships
    law_firm = db.relationship('LawFirm')
    report = db.relationship('FapContestationJudgmentReport', back_populates='cat_records')
    vigencia = db.relationship('FapVigenciaCnpj')
    source_history = db.relationship(
        'FapContestationCatSourceHistory',
        back_populates='cat',
        cascade='all, delete-orphan',
        order_by='FapContestationCatSourceHistory.updated_at.desc()',
    )
    manual_history = db.relationship(
        'FapContestationCatManualHistory',
        back_populates='cat',
        cascade='all, delete-orphan',
        order_by='FapContestationCatManualHistory.created_at.desc()',
    )

    def __repr__(self):
        return f'<FapContestationCat {self.cat_number}>'


class FapContestationCatSourceHistory(db.Model):
    """Histórico de arquivos que adicionaram/alteraram uma CAT."""
    __tablename__ = 'fap_contestation_cat_source_history'
    __table_args__ = (
        db.UniqueConstraint('cat_id', 'report_id', name='uq_cat_source_history_cat_report'),
    )

    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)
    cat_id = db.Column(db.Integer, db.ForeignKey('fap_contestation_cats.id'), nullable=False, index=True)
    report_id = db.Column(
        db.Integer,
        db.ForeignKey('fap_contestation_judgment_reports.id', ondelete='CASCADE'),
        nullable=False,
        index=True,
    )
    knowledge_base_id = db.Column(db.Integer, db.ForeignKey('knowledge_base.id'), index=True)

    action = db.Column(db.String(20), nullable=False, default='updated', index=True)  # added | updated
    transmission_datetime = db.Column(db.DateTime, index=True)
    publication_datetime = db.Column(db.DateTime, index=True)

    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)

    law_firm = db.relationship('LawFirm')
    cat = db.relationship('FapContestationCat', back_populates='source_history')
    report = db.relationship('FapContestationJudgmentReport')
    knowledge_base = db.relationship('KnowledgeBase')

    def __repr__(self):
        return f'<FapContestationCatSourceHistory cat={self.cat_id} report={self.report_id}>'


class FapContestationCatManualHistory(db.Model):
    """Histórico manual de alterações de CATs realizadas por usuários."""
    __tablename__ = 'fap_contestation_cat_manual_history'

    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)
    cat_id = db.Column(db.Integer, db.ForeignKey('fap_contestation_cats.id'), nullable=False, index=True)
    performed_by_user_id = db.Column(db.Integer, db.ForeignKey('users.id'), index=True)

    action = db.Column(db.String(60), nullable=False, default='edit_cat_first_instance_status', index=True)
    old_first_instance_status = db.Column(db.String(30), index=True)
    new_first_instance_status = db.Column(db.String(30), nullable=False, index=True)
    notes = db.Column(db.Text)

    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)

    law_firm = db.relationship('LawFirm')
    cat = db.relationship('FapContestationCat', back_populates='manual_history')
    performed_by_user = db.relationship('User')

    def __repr__(self):
        return f'<FapContestationCatManualHistory cat={self.cat_id} action={self.action}>'


class FapContestationPayrollMass(db.Model):
    """Payroll mass (Massa Salarial) entries extracted from FAP contestation judgment reports."""
    __tablename__ = 'fap_contestation_payroll_masses'
    __table_args__ = (
        db.UniqueConstraint(
            'law_firm_id', 'report_id', 'employer_cnpj', 'competence',
            name='uq_payroll_mass_law_firm_report_cnpj_competence',
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)
    report_id = db.Column(
        db.Integer,
        db.ForeignKey('fap_contestation_judgment_reports.id', ondelete='CASCADE'),
        nullable=False,
        index=True,
    )

    # Link to FAP validity period
    vigencia_id = db.Column(db.Integer, db.ForeignKey('fap_vigencia_cnpjs.id'), index=True)
    vigencia_year = db.Column(db.String(10), index=True)

    # Employer data
    employer_cnpj = db.Column(db.String(20), nullable=False, index=True)
    employer_name = db.Column(db.String(255))

    # Competence period (e.g. "11/2023")
    competence = db.Column(db.String(10), nullable=False, index=True)

    # Financial data
    total_remuneration = db.Column(db.Numeric(18, 2))          # Total Remunerações
    first_instance_requested_value = db.Column(db.Numeric(18, 2))   # Valor Massa Salarial Solicitado (1ª instância)
    second_instance_requested_value = db.Column(db.Numeric(18, 2))  # Valor Massa Salarial Solicitado (2ª instância)

    # Administrative decisions
    first_instance_status = db.Column(db.String(30), index=True)
    first_instance_status_raw = db.Column(db.String(255))
    first_instance_justification = db.Column(db.Text)
    first_instance_opinion = db.Column(db.Text)
    second_instance_status = db.Column(db.String(30), index=True)
    second_instance_status_raw = db.Column(db.String(255))
    second_instance_justification = db.Column(db.Text)
    second_instance_opinion = db.Column(db.Text)
    status = db.Column(db.String(30), default='pending', index=True)
    justification = db.Column(db.Text)
    opinion = db.Column(db.Text)
    notes = db.Column(db.Text)

    # Audit
    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)

    # Relationships
    law_firm = db.relationship('LawFirm')
    report = db.relationship('FapContestationJudgmentReport', back_populates='payroll_mass_records')
    vigencia = db.relationship('FapVigenciaCnpj')
    source_history = db.relationship(
        'FapContestationPayrollMassSourceHistory',
        back_populates='payroll_mass',
        cascade='all, delete-orphan',
        order_by='FapContestationPayrollMassSourceHistory.updated_at.desc()',
    )
    manual_history = db.relationship(
        'FapContestationPayrollMassManualHistory',
        back_populates='payroll_mass',
        cascade='all, delete-orphan',
        order_by='FapContestationPayrollMassManualHistory.created_at.desc()',
    )

    def __repr__(self):
        return f'<FapContestationPayrollMass {self.employer_cnpj} {self.competence}>'


class FapContestationPayrollMassSourceHistory(db.Model):
    """File audit trail for payroll mass entries."""
    __tablename__ = 'fap_contestation_payroll_mass_source_history'
    __table_args__ = (
        db.UniqueConstraint('payroll_mass_id', 'report_id', name='uq_payroll_mass_source_history_mass_report'),
    )

    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)
    payroll_mass_id = db.Column(db.Integer, db.ForeignKey('fap_contestation_payroll_masses.id'), nullable=False, index=True)
    report_id = db.Column(
        db.Integer,
        db.ForeignKey('fap_contestation_judgment_reports.id', ondelete='CASCADE'),
        nullable=False,
        index=True,
    )
    knowledge_base_id = db.Column(db.Integer, db.ForeignKey('knowledge_base.id'), index=True)

    action = db.Column(db.String(20), nullable=False, default='updated', index=True)  # added | updated
    transmission_datetime = db.Column(db.DateTime, index=True)
    publication_datetime = db.Column(db.DateTime, index=True)

    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)

    law_firm = db.relationship('LawFirm')
    payroll_mass = db.relationship('FapContestationPayrollMass', back_populates='source_history')
    report = db.relationship('FapContestationJudgmentReport')
    knowledge_base = db.relationship('KnowledgeBase')

    def __repr__(self):
        return f'<FapContestationPayrollMassSourceHistory mass={self.payroll_mass_id} report={self.report_id}>'


class FapContestationPayrollMassManualHistory(db.Model):
    """User edit history for payroll mass entries."""
    __tablename__ = 'fap_contestation_payroll_mass_manual_history'

    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)
    payroll_mass_id = db.Column(db.Integer, db.ForeignKey('fap_contestation_payroll_masses.id'), nullable=False, index=True)
    performed_by_user_id = db.Column(db.Integer, db.ForeignKey('users.id'), index=True)

    action = db.Column(db.String(60), nullable=False, default='edit_payroll_mass_first_instance_status', index=True)
    old_first_instance_status = db.Column(db.String(30), index=True)
    new_first_instance_status = db.Column(db.String(30), nullable=False, index=True)
    notes = db.Column(db.Text)

    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)

    law_firm = db.relationship('LawFirm')
    payroll_mass = db.relationship('FapContestationPayrollMass', back_populates='manual_history')
    performed_by_user = db.relationship('User')

    def __repr__(self):
        return f'<FapContestationPayrollMassManualHistory mass={self.payroll_mass_id} action={self.action}>'


class FapContestationEmploymentLink(db.Model):
    """Número Médio de Vínculos entries extracted from FAP contestation judgment reports."""
    __tablename__ = 'fap_contestation_employment_links'
    __table_args__ = (
        db.UniqueConstraint(
            'law_firm_id', 'report_id', 'employer_cnpj', 'competence',
            name='uq_employment_link_law_firm_report_cnpj_competence',
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)
    report_id = db.Column(
        db.Integer,
        db.ForeignKey('fap_contestation_judgment_reports.id', ondelete='CASCADE'),
        nullable=False,
        index=True,
    )

    # Link to FAP validity period
    vigencia_id = db.Column(db.Integer, db.ForeignKey('fap_vigencia_cnpjs.id'), index=True)
    vigencia_year = db.Column(db.String(10), index=True)

    # Employer data
    employer_cnpj = db.Column(db.String(20), nullable=False, index=True)
    employer_name = db.Column(db.String(255))

    # Competence period (e.g. "01/2022")
    competence = db.Column(db.String(10), nullable=False, index=True)

    # Quantity data (integer values)
    quantity = db.Column(db.Integer)                               # Quantidade (original)
    first_instance_requested_quantity = db.Column(db.Integer)     # Número Vínculo Solicitado (1ª instância)
    second_instance_requested_quantity = db.Column(db.Integer)    # Número Vínculo Solicitado (2ª instância)

    # Administrative decisions
    first_instance_status = db.Column(db.String(30), index=True)
    first_instance_status_raw = db.Column(db.String(255))
    first_instance_justification = db.Column(db.Text)
    first_instance_opinion = db.Column(db.Text)
    second_instance_status = db.Column(db.String(30), index=True)
    second_instance_status_raw = db.Column(db.String(255))
    second_instance_justification = db.Column(db.Text)
    second_instance_opinion = db.Column(db.Text)
    status = db.Column(db.String(30), default='pending', index=True)
    justification = db.Column(db.Text)
    opinion = db.Column(db.Text)
    notes = db.Column(db.Text)

    # Audit
    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)

    # Relationships
    law_firm = db.relationship('LawFirm')
    report = db.relationship('FapContestationJudgmentReport', back_populates='employment_link_records')
    vigencia = db.relationship('FapVigenciaCnpj')
    source_history = db.relationship(
        'FapContestationEmploymentLinkSourceHistory',
        back_populates='employment_link',
        cascade='all, delete-orphan',
        order_by='FapContestationEmploymentLinkSourceHistory.updated_at.desc()',
    )
    manual_history = db.relationship(
        'FapContestationEmploymentLinkManualHistory',
        back_populates='employment_link',
        cascade='all, delete-orphan',
        order_by='FapContestationEmploymentLinkManualHistory.created_at.desc()',
    )

    def __repr__(self):
        return f'<FapContestationEmploymentLink {self.employer_cnpj} {self.competence}>'


class FapContestationEmploymentLinkSourceHistory(db.Model):
    """File audit trail for employment link entries."""
    __tablename__ = 'fap_contestation_employment_link_source_history'
    __table_args__ = (
        db.UniqueConstraint('employment_link_id', 'report_id', name='uq_el_source_history_link_report'),
    )

    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)
    employment_link_id = db.Column(db.Integer, db.ForeignKey('fap_contestation_employment_links.id'), nullable=False, index=True)
    report_id = db.Column(
        db.Integer,
        db.ForeignKey('fap_contestation_judgment_reports.id', ondelete='CASCADE'),
        nullable=False,
        index=True,
    )
    knowledge_base_id = db.Column(db.Integer, db.ForeignKey('knowledge_base.id'), index=True)

    action = db.Column(db.String(20), nullable=False, default='updated', index=True)  # added | updated
    transmission_datetime = db.Column(db.DateTime, index=True)
    publication_datetime = db.Column(db.DateTime, index=True)

    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)

    law_firm = db.relationship('LawFirm')
    employment_link = db.relationship('FapContestationEmploymentLink', back_populates='source_history')
    report = db.relationship('FapContestationJudgmentReport')
    knowledge_base = db.relationship('KnowledgeBase')

    def __repr__(self):
        return f'<FapContestationEmploymentLinkSourceHistory link={self.employment_link_id} report={self.report_id}>'


class FapContestationEmploymentLinkManualHistory(db.Model):
    """User edit history for employment link entries."""
    __tablename__ = 'fap_contestation_employment_link_manual_history'

    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)
    employment_link_id = db.Column(db.Integer, db.ForeignKey('fap_contestation_employment_links.id'), nullable=False, index=True)
    performed_by_user_id = db.Column(db.Integer, db.ForeignKey('users.id'), index=True)

    action = db.Column(db.String(60), nullable=False, default='edit_employment_link_first_instance_status', index=True)
    old_first_instance_status = db.Column(db.String(30), index=True)
    new_first_instance_status = db.Column(db.String(30), nullable=False, index=True)
    notes = db.Column(db.Text)

    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)

    law_firm = db.relationship('LawFirm')
    employment_link = db.relationship('FapContestationEmploymentLink', back_populates='manual_history')
    performed_by_user = db.relationship('User')

    def __repr__(self):
        return f'<FapContestationEmploymentLinkManualHistory link={self.employment_link_id} action={self.action}>'


class FapContestationTurnoverRate(db.Model):
    """Taxa Média de Rotatividade entries extracted from FAP contestation judgment reports."""
    __tablename__ = 'fap_contestation_turnover_rates'
    __table_args__ = (
        db.UniqueConstraint(
            'law_firm_id', 'report_id', 'employer_cnpj', 'year',
            name='uq_turnover_rate_law_firm_report_cnpj_year',
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)
    report_id = db.Column(
        db.Integer,
        db.ForeignKey('fap_contestation_judgment_reports.id', ondelete='CASCADE'),
        nullable=False,
        index=True,
    )

    # Link to FAP validity period
    vigencia_id = db.Column(db.Integer, db.ForeignKey('fap_vigencia_cnpjs.id'), index=True)
    vigencia_year = db.Column(db.String(10), index=True)

    # Employer data
    employer_cnpj = db.Column(db.String(20), nullable=False, index=True)
    employer_name = db.Column(db.String(255))

    # Year (Ano) — e.g. "2023"
    year = db.Column(db.String(10), nullable=False, index=True)

    # Rate and counts from the document
    turnover_rate = db.Column(db.Numeric(10, 4))     # Taxa de Rotatividade
    admissions = db.Column(db.Integer)                # Admissões
    dismissals = db.Column(db.Integer)                # Rescisões
    initial_links_count = db.Column(db.Integer)       # Número de Vínculos no Início do Ano

    # Per-instance requested values
    first_instance_requested_admissions = db.Column(db.Integer)
    first_instance_requested_dismissals = db.Column(db.Integer)
    first_instance_requested_initial_links = db.Column(db.Integer)
    second_instance_requested_admissions = db.Column(db.Integer)
    second_instance_requested_dismissals = db.Column(db.Integer)
    second_instance_requested_initial_links = db.Column(db.Integer)

    # Administrative decisions
    first_instance_status = db.Column(db.String(30), index=True)
    first_instance_status_raw = db.Column(db.String(255))
    first_instance_justification = db.Column(db.Text)
    first_instance_opinion = db.Column(db.Text)
    second_instance_status = db.Column(db.String(30), index=True)
    second_instance_status_raw = db.Column(db.String(255))
    second_instance_justification = db.Column(db.Text)
    second_instance_opinion = db.Column(db.Text)
    status = db.Column(db.String(30), default='pending', index=True)
    justification = db.Column(db.Text)
    opinion = db.Column(db.Text)
    notes = db.Column(db.Text)

    # Audit
    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)

    # Relationships
    law_firm = db.relationship('LawFirm')
    report = db.relationship('FapContestationJudgmentReport', back_populates='turnover_rate_records')
    vigencia = db.relationship('FapVigenciaCnpj')
    source_history = db.relationship(
        'FapContestationTurnoverRateSourceHistory',
        back_populates='turnover_rate',
        cascade='all, delete-orphan',
        order_by='FapContestationTurnoverRateSourceHistory.updated_at.desc()',
    )
    manual_history = db.relationship(
        'FapContestationTurnoverRateManualHistory',
        back_populates='turnover_rate',
        cascade='all, delete-orphan',
        order_by='FapContestationTurnoverRateManualHistory.created_at.desc()',
    )

    def __repr__(self):
        return f'<FapContestationTurnoverRate {self.employer_cnpj} {self.year}>'


class FapContestationTurnoverRateSourceHistory(db.Model):
    """File audit trail for turnover rate entries."""
    __tablename__ = 'fap_contestation_turnover_rate_source_history'
    __table_args__ = (
        db.UniqueConstraint('turnover_rate_id', 'report_id', name='uq_tr_source_history_rate_report'),
    )

    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)
    turnover_rate_id = db.Column(db.Integer, db.ForeignKey('fap_contestation_turnover_rates.id'), nullable=False, index=True)
    report_id = db.Column(
        db.Integer,
        db.ForeignKey('fap_contestation_judgment_reports.id', ondelete='CASCADE'),
        nullable=False,
        index=True,
    )
    knowledge_base_id = db.Column(db.Integer, db.ForeignKey('knowledge_base.id'), index=True)

    action = db.Column(db.String(20), nullable=False, default='updated', index=True)
    transmission_datetime = db.Column(db.DateTime, index=True)
    publication_datetime = db.Column(db.DateTime, index=True)

    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)

    law_firm = db.relationship('LawFirm')
    turnover_rate = db.relationship('FapContestationTurnoverRate', back_populates='source_history')
    report = db.relationship('FapContestationJudgmentReport')
    knowledge_base = db.relationship('KnowledgeBase')

    def __repr__(self):
        return f'<FapContestationTurnoverRateSourceHistory rate={self.turnover_rate_id} report={self.report_id}>'


class FapContestationTurnoverRateManualHistory(db.Model):
    """User edit history for turnover rate entries."""
    __tablename__ = 'fap_contestation_turnover_rate_manual_history'

    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)
    turnover_rate_id = db.Column(db.Integer, db.ForeignKey('fap_contestation_turnover_rates.id'), nullable=False, index=True)
    performed_by_user_id = db.Column(db.Integer, db.ForeignKey('users.id'), index=True)

    action = db.Column(db.String(60), nullable=False, default='edit_turnover_rate_first_instance_status', index=True)
    old_first_instance_status = db.Column(db.String(30), index=True)
    new_first_instance_status = db.Column(db.String(30), nullable=False, index=True)
    notes = db.Column(db.Text)

    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)

    law_firm = db.relationship('LawFirm')
    turnover_rate = db.relationship('FapContestationTurnoverRate', back_populates='manual_history')
    performed_by_user = db.relationship('User')

    def __repr__(self):
        return f'<FapContestationTurnoverRateManualHistory rate={self.turnover_rate_id} action={self.action}>'



class FapCompany(db.Model):
    """Tabela fap_companies - Empresas sincronizadas da API FAP/Dataprev por escritório."""
    __tablename__ = 'fap_companies'
    __table_args__ = (
        db.UniqueConstraint('law_firm_id', 'cnpj', name='uq_fap_companies_law_firm_cnpj'),
    )

    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)

    cnpj = db.Column(db.String(20), nullable=False, index=True)
    nome = db.Column(db.String(500))
    tipo_procuracao_codigo = db.Column(db.String(100))
    tipo_procuracao_descricao = db.Column(db.String(255))
    # Desde quando a empresa vinculou o CPF do login no gov.br (``dataCriacao``
    # de ``empresasVinculadas``). NULL = não veio na última leitura completa.
    egov_vinculo_desde = db.Column(db.Date, nullable=True)

    synced_at = db.Column(db.DateTime, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)

    law_firm = db.relationship('LawFirm')

    def __repr__(self):
        return f'<FapCompany cnpj={self.cnpj} nome={self.nome}>'


class FapCompanyGroup(db.Model):
    """Tabela fap_company_groups — mapeia CNPJ raiz → grupo empresarial.

    Um grupo empresarial reúne várias empresas outorgantes: ADSERVI, por
    exemplo, tem ~15 raízes distintas. A origem é uma planilha mantida pelo
    escritório (CNPJ Raiz Outorgante | Grupo | Razão Social), onde toda empresa
    tem grupo — quem não faz parte de um recebe o próprio nome ou apelido.

    **Chaveada por ``cnpj_raiz``, sem FK para fap_companies, de propósito:**
    duas das três sincronizações de empresas apagam quem não voltou da API, e a
    planilha inclui empresas de que o escritório *já teve* procuração. Uma
    coluna em ``FapCompany`` seria apagada junto com a empresa.
    """
    __tablename__ = 'fap_company_groups'
    __table_args__ = (
        # Uma empresa pertence a um grupo só.
        db.UniqueConstraint('law_firm_id', 'cnpj_raiz',
                            name='uq_fap_company_groups_law_firm_cnpj_raiz'),
        # Grupo → raízes, que é exatamente a consulta que o filtro faz.
        db.Index('ix_fap_company_groups_law_firm_chave',
                 'law_firm_id', 'grupo_chave'),
    )

    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)

    cnpj_raiz = db.Column(db.String(8), nullable=False)

    # grupo_nome preserva o texto como veio; grupo_chave é o normalizado usado
    # para casar e agrupar — sem ele "ÁGUIA SISTEMAS" e "Águia Sistemas"
    # viravam dois grupos, já que a coluna da planilha é texto digitado.
    grupo_nome = db.Column(db.String(255), nullable=False)
    grupo_chave = db.Column(db.String(255), nullable=False)

    origem = db.Column(db.String(20), nullable=False, default='manual')  # planilha | manual
    razao_social_origem = db.Column(db.String(500))

    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)

    law_firm = db.relationship('LawFirm')

    def __repr__(self):
        return f'<FapCompanyGroup raiz={self.cnpj_raiz} grupo={self.grupo_nome}>'


class FapAutoImportedContestacao(db.Model):
    """Tabela fap_auto_imported_contestacoes - Rastreia contestações importadas via importação automática FAP."""
    __tablename__ = 'fap_auto_imported_contestacoes'
    __table_args__ = (
        db.UniqueConstraint('law_firm_id', 'contestacao_id', 'cnpj', name='uq_fap_auto_imported_law_firm_contestacao_cnpj'),
    )

    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)
    report_id = db.Column(db.Integer, db.ForeignKey('fap_contestation_judgment_reports.id'), nullable=False, index=True)

    contestacao_id = db.Column(db.Integer, nullable=False, index=True)
    cnpj = db.Column(db.String(20), nullable=False, index=True)
    year = db.Column(db.Integer, nullable=False)
    original_filename = db.Column(db.String(255))

    imported_at = db.Column(db.DateTime, default=datetime.now, nullable=False)

    law_firm = db.relationship('LawFirm')
    report = db.relationship('FapContestationJudgmentReport')

    def __repr__(self):
        return f'<FapAutoImportedContestacao contestacao_id={self.contestacao_id} cnpj={self.cnpj}>'


class JudicialProcessCitedBenefit(db.Model):
    """Tabela judicial_process_cited_benefits - Benefits mentioned in the process but not part of the action."""
    __tablename__ = 'judicial_process_cited_benefits'
    __table_args__ = (
        db.UniqueConstraint('process_id', 'benefit_number', name='uq_jpcb_process_benefit_number'),
    )

    id = db.Column(db.Integer, primary_key=True)
    process_id = db.Column(db.Integer, db.ForeignKey('judicial_processes.id'), nullable=False, index=True)

    benefit_number = db.Column(db.String(50), nullable=False, index=True)
    nit_number = db.Column(db.String(50), index=True)
    insured_name = db.Column(db.String(255))
    benefit_type = db.Column(db.String(20), index=True)
    fap_vigencia_year = db.Column(db.String(10), index=True)

    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)

    process = db.relationship('JudicialProcess', back_populates='cited_benefits')

    def __repr__(self):
        return f'<JudicialProcessCitedBenefit {self.benefit_number} - Process {self.process_id}>'


class FapWebContestacao(db.Model):
    """Tabela fap_web_contestacoes — Contestações sincronizadas do portal FAP/Dataprev.

    Armazena cada contestação (primeira ou segunda instância) retornada pela API FAP,
    vinculada a um estabelecimento (CNPJ) e ano de vigência. Serve de base para o
    Painel FAP sem depender do fluxo de importação manual de PDFs.
    """
    __tablename__ = 'fap_web_contestacoes'
    __table_args__ = (
        db.UniqueConstraint(
            'law_firm_id', 'contestacao_id',
            name='uq_fap_web_contestacoes_law_firm_contestacao',
        ),
        # Cobre a agregação do dashboard (contestações por deferimento, por
        # empresa): o MySQL resolve o GROUP BY só no índice, sem tocar nas
        # linhas — e portanto sem ler os ~2 KB de raw_data de cada uma.
        db.Index(
            'ix_fap_web_contestacoes_firm_raiz_deferimento',
            'law_firm_id', 'cnpj_raiz', 'deferimento_descricao',
        ),
        # "Contestações cadastradas recentemente" ordena por created_at, que não
        # era indexado — o MySQL resolvia com "Using filesort" sobre a tabela
        # inteira. O id no fim casa com o desempate usado na ordenação.
        db.Index(
            'ix_fap_web_contestacoes_firm_created_at',
            'law_firm_id', 'created_at', 'id',
        ),
        # Gráficos por situação (geral e por empresa) e por vigência.
        db.Index(
            'ix_fap_web_contestacoes_firm_raiz_situacao',
            'law_firm_id', 'cnpj_raiz', 'situacao_descricao',
        ),
        db.Index(
            'ix_fap_web_contestacoes_firm_ano_vigencia',
            'law_firm_id', 'ano_vigencia',
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)
    fap_company_id = db.Column(db.Integer, db.ForeignKey('fap_companies.id'), nullable=True, index=True)

    # ── Identificação da contestação ──────────────────────────────────
    contestacao_id = db.Column(db.Integer, nullable=False, index=True)   # id retornado pela API FAP
    cnpj           = db.Column(db.String(20), nullable=False, index=True) # CNPJ do estabelecimento (14 dígitos)
    cnpj_raiz      = db.Column(db.String(10), nullable=False, index=True) # 8 primeiros dígitos (CNPJ raiz)
    ano_vigencia   = db.Column(db.Integer, nullable=False, index=True)

    # ── Instância ────────────────────────────────────────────────────
    # Exemplos: ADMINISTRATIVO_PRIMEIRA_INSTANCIA / ADMINISTRATIVO_SEGUNDA_INSTANCIA
    instancia_codigo    = db.Column(db.String(100))
    instancia_descricao = db.Column(db.String(255))

    # ── Situação / status ────────────────────────────────────────────
    situacao_codigo    = db.Column(db.String(100), index=True)
    situacao_descricao = db.Column(db.String(255))

    # ── Deferimento (resultado do julgamento) ─────────────────────────
    # Extraída de raw_data['deferimento']['descricao'] durante a sincronização.
    # Coluna dedicada para permitir agregar direto em SQL: sem ela o dashboard
    # precisava trazer o raw_data das 11 mil linhas (~23 MB) só para contar
    # quantas caem em cada status. Indexada em ix_fap_web_contestacoes_firm_raiz_deferimento.
    deferimento_descricao = db.Column(db.String(255))

    # ── Protocolo e transmissão ───────────────────────────────────────
    protocolo       = db.Column(db.String(100), index=True)
    data_transmissao = db.Column(db.DateTime)

    # ── Publicação no D.O.U. ──────────────────────────────────────────
    # Extraída de raw_data['dataDOU'] durante a sincronização. Coluna
    # dedicada (indexada) para permitir ordenação/filtro direto em SQL.
    data_dou_date   = db.Column(db.Date, index=True)

    # ── Vínculo com relatório importado (opcional) ────────────────────
    report_id = db.Column(
        db.Integer,
        db.ForeignKey('fap_contestation_judgment_reports.id'),
        nullable=True,
        index=True,
    )

    # ── Dados brutos da API ───────────────────────────────────────────
    raw_data = db.Column(db.Text)  # JSON completo retornado pela API FAP

    # ── Arquivo baixado ───────────────────────────────────────────────
    file_path = db.Column(db.String(500))  # Caminho relativo do PDF baixado em uploads/

    # A qual situação o PDF em disco corresponde. O relatório da DATAPREV muda
    # de conteúdo conforme o estágio: enquanto "Transmitida" ele traz só as
    # justificativas; publicado, traz Status, Parecer e o Sumário. Sem esta
    # coluna a fila de download (que só olhava `file_path IS NULL`) nunca
    # rebaixava o arquivo capturado em voo, e o banco dizia "Indeferimento
    # Total" com um PDF de meses antes, sem resultado nenhum.
    # NULL = origem desconhecida (arquivo anterior a esta coluna); o backfill
    # `scripts/backfill_fap_file_situacao.py` preenche lendo a 1ª página.
    file_situacao_codigo = db.Column(db.String(100), index=True)

    # ── Controle de reprocessamento ───────────────────────────────────
    needs_reprocess = db.Column(db.Boolean, nullable=False, default=False, index=True)

    # ── Controle ─────────────────────────────────────────────────────
    last_synced_at = db.Column(db.DateTime, default=datetime.now, nullable=False)
    created_at     = db.Column(db.DateTime, default=datetime.now, nullable=False)
    updated_at     = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)

    # ── Relacionamentos ───────────────────────────────────────────────
    law_firm    = db.relationship('LawFirm')
    fap_company = db.relationship('FapCompany')
    report      = db.relationship('FapContestationJudgmentReport')
    change_history = db.relationship(
        'FapWebContestacaoChangeHistory',
        back_populates='contestacao',
        cascade='all, delete-orphan',
        lazy='dynamic',
    )

    @property
    def data_dou(self):
        """Data de publicação no D.O.U. como string 'DD/MM/YYYY' ou None.

        Prefere a coluna ``data_dou_date`` (populada na sincronização). Para
        registros antigos ainda não migrados, faz fallback no JSON raw_data.
        """
        if self.data_dou_date:
            return self.data_dou_date.strftime('%d/%m/%Y')
        if not self.raw_data:
            return None
        try:
            import json as _json
            raw = _json.loads(self.raw_data)
            s = raw.get('dataDOU')
            if not s:
                return None
            from datetime import datetime as _dt
            return _dt.fromisoformat(s[:10]).strftime('%d/%m/%Y')
        except Exception:
            return None

    @staticmethod
    def filtro_arquivo_defasado():
        """Condição SQL: o PDF em disco não corresponde à situação atual.

        Fonte única das três filas de download (cron, painel e script avulso) e
        do teste. `file_situacao_codigo` NULL fica de FORA de propósito: é
        "origem desconhecida" (arquivo anterior à coluna), e tratá-lo como
        defasado dispararia o rebaixamento do acervo inteiro de uma vez. Quem
        classifica esses é `scripts/backfill_fap_file_situacao.py`.
        """
        return db.and_(
            FapWebContestacao.file_path.isnot(None),
            FapWebContestacao.file_situacao_codigo.isnot(None),
            FapWebContestacao.situacao_codigo.isnot(None),
            FapWebContestacao.file_situacao_codigo != FapWebContestacao.situacao_codigo,
        )

    @staticmethod
    def filtro_pendente_download():
        """Condição SQL: precisa baixar — sem arquivo OU com arquivo defasado."""
        return db.or_(
            FapWebContestacao.file_path.is_(None),
            FapWebContestacao.filtro_arquivo_defasado(),
        )

    @staticmethod
    def extract_deferimento_descricao(item):
        """Descrição do deferimento a partir do item da API FAP (ou None).

        Fonte única usada pelas duas sincronizações (painel e cron) e pelo
        backfill da migration, para que a coluna ``deferimento_descricao``
        seja sempre derivada do JSON da mesma forma.
        """
        deferimento = (item or {}).get('deferimento') or {}
        return (deferimento.get('descricao') or '').strip() or None

    def __repr__(self):
        return f'<FapWebContestacao id={self.contestacao_id} cnpj={self.cnpj} ano={self.ano_vigencia}>'


class FapWebContestacaoChangeHistory(db.Model):
    """Histórico de mudanças detectadas durante a sincronização das contestações FAP."""

    __tablename__ = 'fap_web_contestacao_change_history'

    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)
    contestacao_db_id = db.Column(
        db.Integer,
        db.ForeignKey('fap_web_contestacoes.id', ondelete='CASCADE'),
        nullable=False,
        index=True,
    )

    contestacao_id = db.Column(db.Integer, nullable=False, index=True)
    cnpj = db.Column(db.String(20), nullable=False, index=True)
    cnpj_raiz = db.Column(db.String(10), nullable=False, index=True)
    ano_vigencia = db.Column(db.Integer, nullable=False, index=True)

    change_type = db.Column(db.String(30), nullable=False, default='updated', index=True)
    changed_fields = db.Column(db.Text)
    old_values = db.Column(db.Text)
    new_values = db.Column(db.Text)

    synced_at = db.Column(db.DateTime, nullable=False, index=True)
    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)

    law_firm = db.relationship('LawFirm')
    contestacao = db.relationship('FapWebContestacao', back_populates='change_history')

    def __repr__(self):
        return (
            f'<FapWebContestacaoChangeHistory contestacao_id={self.contestacao_id} '
            f'change_type={self.change_type} synced_at={self.synced_at}>'
        )


class FapWebProcuracao(db.Model):
    """Tabela fap_web_procuracoes — Procurações eletrônicas sincronizadas do portal FAP/Dataprev.

    Armazena cada procuração retornada pela API /gateway/fap/v1/procuracoes,
    identificada pelo número de protocolo por escritório.
    """
    __tablename__ = 'fap_web_procuracoes'
    __table_args__ = (
        db.UniqueConstraint(
            'law_firm_id', 'protocolo',
            name='uq_fap_web_procuracoes_law_firm_protocolo',
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)

    # ── Identificação ────────────────────────────────────────────────
    protocolo = db.Column(db.String(50), nullable=False, index=True)

    # ── Tipo de procuração ────────────────────────────────────────────
    tipo_procuracao_codigo    = db.Column(db.String(100))
    tipo_procuracao_descricao = db.Column(db.String(255))

    # ── Situação ──────────────────────────────────────────────────────
    situacao_codigo    = db.Column(db.String(100), index=True)
    situacao_descricao = db.Column(db.String(255))

    # ── Vigência ──────────────────────────────────────────────────────
    data_inicio = db.Column(db.Date)
    data_fim    = db.Column(db.Date)

    # ── Outorgante ────────────────────────────────────────────────────
    cnpj_raiz_outorgante   = db.Column(db.String(20), index=True)
    nome_empresa_outorgante = db.Column(db.String(500))

    # ── Outorgado (CPF ou CNPJ raiz) ──────────────────────────────────
    cpf_outorgado        = db.Column(db.String(20), index=True)   # presente quando pessoa física
    cnpj_raiz_outorgado  = db.Column(db.String(20), index=True)   # presente quando pessoa jurídica

    # ── Data de cadastro na API ────────────────────────────────────────
    data_cadastro = db.Column(db.DateTime)

    # ── Dados brutos ───────────────────────────────────────────────────
    raw_data = db.Column(db.Text)

    # ── Controle ──────────────────────────────────────────────────────
    last_synced_at = db.Column(db.DateTime, default=datetime.now, nullable=False)
    created_at     = db.Column(db.DateTime, default=datetime.now, nullable=False)
    updated_at     = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)

    law_firm = db.relationship('LawFirm')
    change_history = db.relationship(
        'FapWebProcuracaoChangeHistory',
        back_populates='procuracao',
        cascade='all, delete-orphan',
        lazy='dynamic',
    )

    def __repr__(self):
        return f'<FapWebProcuracao protocolo={self.protocolo} outorgante={self.cnpj_raiz_outorgante}>'


class FapWebProcuracaoChangeHistory(db.Model):
    """Histórico de mudanças detectadas na sincronização das procurações FAP.

    Espelha ``FapWebContestacaoChangeHistory``. É a fonte das duas notificações
    de procurações: a janela é ``synced_at``, e ``is_alertavel`` marca as linhas
    que merecem e-mail (situação e vigência) — as demais ficam só como auditoria.
    """

    __tablename__ = 'fap_web_procuracoes_change_history'

    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)
    procuracao_db_id = db.Column(
        db.Integer,
        db.ForeignKey('fap_web_procuracoes.id', ondelete='CASCADE'),
        nullable=False,
        index=True,
    )

    protocolo = db.Column(db.String(50), nullable=False, index=True)

    # Desnormalizados de propósito: o e-mail monta a lista sem JOIN.
    cnpj_raiz_outorgante    = db.Column(db.String(20), index=True)
    nome_empresa_outorgante = db.Column(db.String(500))

    change_type    = db.Column(db.String(30), nullable=False, default='updated', index=True)
    changed_fields = db.Column(db.Text)
    old_values     = db.Column(db.Text)
    new_values     = db.Column(db.Text)

    # A mudança cruza ALERT_FIELDS? Gravado aqui para o e-mail não precisar
    # abrir o JSON de changed_fields linha a linha.
    is_alertavel = db.Column(db.Boolean, nullable=False, default=False, index=True)

    synced_at  = db.Column(db.DateTime, nullable=False, index=True)
    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)

    law_firm   = db.relationship('LawFirm')
    procuracao = db.relationship('FapWebProcuracao', back_populates='change_history')

    def __repr__(self):
        return (
            f'<FapWebProcuracaoChangeHistory protocolo={self.protocolo} '
            f'change_type={self.change_type} synced_at={self.synced_at}>'
        )


class FapCalculoEstabelecimento(db.Model):
    """Um estabelecimento numa vigência, como a Consulta do FAP o enxerga.

    Guarda o cálculo atual (e o original) e o histórico de cálculos, para saber
    de onde vieram os itens de ``fap_calculo_itens`` e se há o que buscar.
    ``situacao``: ok | sem_calculo | sem_acesso | erro.
    """
    __tablename__ = 'fap_calculo_estabelecimentos'
    __table_args__ = (
        db.UniqueConstraint('law_firm_id', 'ano_vigencia', 'cnpj', name='uq_fap_calc_estab'),
    )

    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)
    ano_vigencia = db.Column(db.Integer, nullable=False, index=True)
    cnpj = db.Column(db.String(14), nullable=False, index=True)
    cnpj_raiz = db.Column(db.String(8), nullable=False, index=True)

    calculo_atual_id = db.Column(db.BigInteger)
    calculo_atual_tipo = db.Column(db.String(80))
    calculo_atual_data = db.Column(db.Date)
    calculo_original_id = db.Column(db.BigInteger)
    tem_itens = db.Column(db.Boolean, nullable=False, default=False)
    # Lista {id, tipo, data} do /calculos, mais recente primeiro.
    historico_json = db.Column(db.Text)
    protocolo = db.Column(db.String(80))  # contestação ou "Processo Judicial nº <CNJ>" (46)

    situacao = db.Column(db.String(20))
    erro = db.Column(db.String(255))
    synced_at = db.Column(db.DateTime)  # UTC

    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)

    law_firm = db.relationship('LawFirm')

    def __repr__(self):
        return f'<FapCalculoEstabelecimento {self.cnpj}/{self.ano_vigencia} {self.situacao}>'


class FapCalculoItem(db.Model):
    """Benefício (B91/B92/B93/B94) ou CAT do cálculo FAP, como veio da Consulta do FAP.

    ``identificador`` é o NB ou o número da CAT. Mesmo número em vigências
    diferentes são linhas diferentes (``ano_vigencia`` faz parte da chave).
    """
    __tablename__ = 'fap_calculo_itens'
    __table_args__ = (
        db.UniqueConstraint(
            'law_firm_id', 'ano_vigencia', 'cnpj', 'tipo', 'identificador',
            name='uq_fap_calc_item',
        ),
        db.Index('ix_fap_calc_item_firm_cpf', 'law_firm_id', 'cpf'),
        db.Index('ix_fap_calc_item_firm_nit', 'law_firm_id', 'nit'),
        db.Index('ix_fap_calc_item_firm_ident', 'law_firm_id', 'identificador'),
        db.Index('ix_fap_calc_item_firm_ano_tipo', 'law_firm_id', 'ano_vigencia', 'tipo'),
        db.Index('ix_fap_calc_item_firm_raiz', 'law_firm_id', 'cnpj_raiz'),
    )

    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)
    ano_vigencia = db.Column(db.Integer, nullable=False)
    cnpj = db.Column(db.String(14), nullable=False)
    cnpj_raiz = db.Column(db.String(8), nullable=False)
    tipo = db.Column(db.String(4), nullable=False)  # B91|B92|B93|B94|CAT
    identificador = db.Column(db.String(30), nullable=False)  # NB ou nº da CAT

    nit = db.Column(db.String(20))
    cpf = db.Column(db.String(11))
    data_nascimento = db.Column(db.Date)
    valor_mensal = db.Column(db.Numeric(14, 2))
    total_pago = db.Column(db.Numeric(14, 2))
    data_despacho = db.Column(db.Date)
    data_inicio = db.Column(db.Date)
    data_cessacao = db.Column(db.Date)
    data_inicio_contabilizacao = db.Column(db.Date)
    data_fim_contabilizacao = db.Column(db.Date)
    meses_contabilizacao = db.Column(db.Numeric(10, 4))
    bloqueio = db.Column(db.Boolean)
    estado_atual = db.Column(db.String(20))
    estado_original = db.Column(db.String(20))
    calculo_id = db.Column(db.BigInteger)
    cnpj_original = db.Column(db.String(14))
    cnpj_atribuido = db.Column(db.String(14))
    data_acidente = db.Column(db.Date)
    data_cadastro_cat = db.Column(db.Date)
    data_obito = db.Column(db.Date)
    recibo_esocial = db.Column(db.String(60))
    raw_json = db.Column(db.Text)

    first_seen_at = db.Column(db.DateTime)  # UTC
    last_seen_at = db.Column(db.DateTime)   # UTC

    law_firm = db.relationship('LawFirm')

    def __repr__(self):
        return f'<FapCalculoItem {self.tipo} {self.identificador} {self.cnpj}/{self.ano_vigencia}>'


class FapContestacaoAnexo(db.Model):
    """Documento que o escritório anexou a uma contestação do FAP (FB-08).

    Vem do "Visualizar Anexos" de cada recálculo da Consulta do FAP, baixado
    por ``scripts/fap_baixar_anexos.py``; uma linha por anexo do portal. O
    ``benefit_id`` é resolvido em Python no registro (vigência + CNPJ + NB),
    para a Central filtrar por inteiro e nunca cruzar texto com ``benefits``
    (a lição da collation do cálculo FAP). ``texto`` é o PDF lido sem IA;
    ``tipo_documento`` e ``campos_json`` saem dele por regra.
    """
    __tablename__ = 'fap_contestacao_anexos'
    __table_args__ = (
        db.UniqueConstraint('law_firm_id', 'anexo_id', name='uq_fap_anexo_escritorio'),
        db.Index('ix_fap_anexo_beneficio', 'law_firm_id', 'ano_vigencia', 'cnpj', 'nb'),
    )

    TEXTO_PENDENTE = 'pendente'
    TEXTO_OK = 'ok'
    TEXTO_VAZIO = 'sem_texto'
    TEXTO_ERRO = 'erro'

    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)
    anexo_id = db.Column(db.BigInteger, nullable=False)            # id do anexo no portal
    ano_vigencia = db.Column(db.Integer, nullable=False, index=True)
    cnpj = db.Column(db.String(14), nullable=False)
    cnpj_raiz = db.Column(db.String(8), nullable=False, index=True)
    recalculo_id = db.Column(db.BigInteger, nullable=False, index=True)
    recalculo_tipo = db.Column(db.String(80))
    recalculo_data = db.Column(db.Date)
    instancia = db.Column(db.SmallInteger, index=True)             # 1, 2 ou NULL (recálculo de outro tipo)
    elemento = db.Column(db.String(40), index=True)                # BENEFICIO, MASSA_SALARIAL…
    id_elemento = db.Column(db.BigInteger)
    nb = db.Column(db.String(20), index=True)                      # só dígitos
    benefit_id = db.Column(db.Integer, db.ForeignKey('benefits.id', ondelete='SET NULL'), index=True)
    nome = db.Column(db.String(255))
    data_envio = db.Column(db.Date)
    tamanho = db.Column(db.Integer)
    arquivo = db.Column(db.String(500))                            # relativo à pasta do escritório
    texto = db.Column(db.Text(16777215))                           # MEDIUMTEXT
    texto_status = db.Column(db.String(20), nullable=False, default='pendente', index=True)
    tipo_documento = db.Column(db.String(20), index=True)          # CONBAS, INFBEN, HISMED, CAT, CNIS, ESOCIAL, OUTRO
    campos_json = db.Column(db.Text)
    index_status = db.Column(db.String(20), index=True)            # NULL (falta), ok, erro
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def __repr__(self):
        return f'<FapContestacaoAnexo {self.anexo_id} {self.nb} {self.cnpj}/{self.ano_vigencia}>'


class SeguradoNome(db.Model):
    """Nome do segurado obtido por consulta de CPF — o FAP não informa nome.

    Uma linha por (escritório, CPF): o botão "Revelar nome" consulta uma vez e
    toda tela, o MCP e a próxima pessoa reaproveitam. Guarda só o nome — o
    fornecedor devolve também sexo e nome da mãe, que não entram (LGPD: o mínimo
    necessário). CPF não encontrado também fica registrado, para não pagar de
    novo pela mesma resposta. ``nascimento_diverge`` marca quando a data de
    nascimento do fornecedor não bate com a do FAP: o nome pode ser de outra
    pessoa, e a tela avisa.
    """
    __tablename__ = 'segurado_nomes'
    __table_args__ = (
        db.UniqueConstraint('law_firm_id', 'cpf', name='uq_segurado_nome_firm_cpf'),
    )

    STATUS_ENCONTRADO = 'encontrado'
    STATUS_NAO_ENCONTRADO = 'nao_encontrado'

    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)
    cpf = db.Column(db.String(11), nullable=False)
    nome = db.Column(db.String(255))
    status = db.Column(db.String(20), nullable=False)
    nascimento_diverge = db.Column(db.Boolean, nullable=False, default=False)
    fonte = db.Column(db.String(40), nullable=False)
    # 'tela' (botão) ou 'mcp' (Claude) — o limite diário por usuário vale só para o MCP.
    origem = db.Column(db.String(10), nullable=False, default='tela', server_default='tela')
    # Usuário apagado não leva o nome junto: o vínculo vira NULL.
    consultado_por_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='SET NULL'))
    consultado_em = db.Column(db.DateTime, nullable=False)  # UTC

    def __repr__(self):
        return f'<SeguradoNome {self.cpf[:3]}… {self.status}>'


# ═══════════════════════════════════════════════════════════════════════════════
# FAP REVIEW MODULE — Revisão de Petição Inicial FAP
# ═══════════════════════════════════════════════════════════════════════════════


class FapReviewPromptVersion(db.Model):
    """Tabela fap_review_prompt_versions - Versionamento de prompts dos agentes FAP Review"""
    __tablename__ = 'fap_review_prompt_versions'
    __table_args__ = (
        db.Index('ix_fap_review_prompt_versions_law_firm_prompt_type', 'law_firm_id', 'prompt_type'),
        db.Index('ix_fap_review_prompt_versions_is_active', 'is_active'),
    )

    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)
    version_number = db.Column(db.Integer, nullable=False)
    prompt_type = db.Column(
        db.String(50),
        nullable=False,
        comment='revisor, training, revisor_identity, revisor_rules, revisor_output_format, training_identity, training_rules, training_update_policy'
    )
    content = db.Column(db.Text(16777215), nullable=False)  # MEDIUMTEXT — prompts longos
    change_note = db.Column(db.String(255), comment='Descrição curta do que mudou nesta versão')
    is_active = db.Column(db.Boolean, default=False, nullable=False)
    created_by_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)

    law_firm = db.relationship('LawFirm')
    created_by = db.relationship('User')

    def __repr__(self):
        return f'<FapReviewPromptVersion v{self.version_number} type={self.prompt_type}>'


class FapReviewReferenceVersion(db.Model):
    """Tabela fap_review_reference_versions - Versionamento de documentos de referência (manual, casos, etc)"""
    __tablename__ = 'fap_review_reference_versions'
    __table_args__ = (
        db.Index('ix_fap_review_reference_versions_law_firm_ref_type', 'law_firm_id', 'reference_type'),
        db.Index('ix_fap_review_reference_versions_is_active', 'is_active'),
    )

    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)
    version_number = db.Column(db.Integer, nullable=False)
    reference_type = db.Column(
        db.String(50),
        nullable=False,
        comment='manual_fap, casos_referencia, project_instructions'
    )
    content = db.Column(db.Text(16777215), nullable=False)  # MEDIUMTEXT — suporta até ~16MB
    change_note = db.Column(db.String(255), comment='Descrição curta do que mudou nesta versão')
    is_active = db.Column(db.Boolean, default=False, nullable=False)
    created_by_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)

    law_firm = db.relationship('LawFirm')
    created_by = db.relationship('User')

    def __repr__(self):
        return f'<FapReviewReferenceVersion v{self.version_number} type={self.reference_type}>'


class FapReviewSetting(db.Model):
    """Tabela fap_review_settings - Configurações do módulo FAP Review por escritório"""
    __tablename__ = 'fap_review_settings'

    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, unique=True, index=True)

    # Modelos LLM
    reviewer_model = db.Column(db.String(100), default='gpt-4o-mini', nullable=False)
    training_model = db.Column(db.String(100), default='gpt-4o-mini', nullable=False)

    # Configurações de comportamento
    reviewer_temperature = db.Column(db.Float, default=0.0, nullable=False)
    training_temperature = db.Column(db.Float, default=0.7, nullable=False)

    # Políticas de atualização — LEGADO, não são lidas por nada.
    # Ficaram como gate do treinamento e nasciam False: o fluxo rodava inteiro,
    # gastava as chamadas de LLM e anunciava sucesso sem gravar nada. Hoje a
    # decisão é tomada na prévia do treinamento, com o texto à vista (o que
    # gravar) e nos botões Salvar rascunho / Salvar e ativar (se já vale).
    # Mantidas só para não exigir migration; não voltar a usá-las.
    auto_update_manual = db.Column(db.Boolean, default=False)
    auto_update_cases = db.Column(db.Boolean, default=False)
    require_approval_before_publish = db.Column(db.Boolean, default=True)
    enable_continuous_learning = db.Column(db.Boolean, default=True)

    # Status dos agentes
    reviewer_enabled = db.Column(db.Boolean, default=True)
    training_enabled = db.Column(db.Boolean, default=True)

    created_by_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)

    law_firm = db.relationship('LawFirm')
    created_by = db.relationship('User')

    def __repr__(self):
        return f'<FapReviewSetting law_firm_id={self.law_firm_id}>'


class FapReviewPetition(db.Model):
    """Tabela fap_review_petitions - Agrupa revisões de uma mesma petição do escritório."""
    __tablename__ = 'fap_review_petitions'
    __table_args__ = (
        db.Index('ix_fap_review_petitions_law_firm_status', 'law_firm_id', 'workflow_status'),
        db.UniqueConstraint(
            'law_firm_id',
            'office_document_identifier',
            name='uq_fap_review_petitions_office_identifier',
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)
    created_by_id = db.Column(db.Integer, db.ForeignKey('users.id'))

    office_document_identifier = db.Column(db.String(96), nullable=False)
    title = db.Column(db.String(255), nullable=False)
    workflow_status = db.Column(
        db.String(30),
        default='new',
        nullable=False,
        comment='new, in_review, awaiting_adjustments, ready_for_filing, filed, archived',
    )
    latest_revision_id = db.Column(db.Integer, db.ForeignKey('fap_review_executions.id'))
    revision_count = db.Column(db.Integer, default=0, nullable=False)
    last_reviewed_at = db.Column(db.DateTime)
    status_changed_at = db.Column(db.DateTime, default=datetime.now,
                                  comment='Momento da última mudança de workflow_status')

    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)

    law_firm = db.relationship('LawFirm')
    created_by = db.relationship('User', foreign_keys=[created_by_id])
    latest_revision = db.relationship(
        'FapReviewExecution',
        foreign_keys=[latest_revision_id],
        post_update=True,
    )
    revisions = db.relationship(
        'FapReviewExecution',
        foreign_keys='FapReviewExecution.petition_id',
        back_populates='petition',
        lazy='dynamic',
    )

    def __repr__(self):
        return f'<FapReviewPetition id={self.id} status={self.workflow_status}>'


class FapReviewExecution(db.Model):
    """Tabela fap_review_executions - Registro de execuções do Agente Revisor e Agente de Treinamento"""
    __tablename__ = 'fap_review_executions'
    __table_args__ = (
        db.Index('ix_fap_review_executions_law_firm_status', 'law_firm_id', 'status'),
        db.Index('ix_fap_review_executions_law_firm_document_identifier', 'law_firm_id', 'law_firm_document_identifier'),
        db.Index('ix_fap_review_executions_petition_id', 'petition_id'),
        db.Index('ix_fap_review_executions_user_id', 'user_id'),
        db.Index('ix_fap_review_executions_execution_type', 'execution_type'),
    )

    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    # Sem index=True: o índice já é declarado em __table_args__ com este mesmo
    # nome. Declarado nos dois lugares, o create_all tentava criá-lo duas vezes
    # e falhava — quebrando a criação de um banco do zero.
    petition_id = db.Column(db.Integer, db.ForeignKey('fap_review_petitions.id'))

    execution_type = db.Column(db.String(50), nullable=False, comment='revision, training')
    status = db.Column(db.String(20), default='pending', nullable=False, comment='pending, processing, completed, failed')
    revision_number = db.Column(db.Integer, comment='Número sequencial da revisão dentro da petição')

    # Documentos
    main_document_path = db.Column(db.String(500))
    main_document_filename = db.Column(db.String(255))
    law_firm_document_identifier = db.Column(
        db.String(96),
        comment='Identificador determinístico do documento, escopado por escritório',
    )
    auxiliary_documents_count = db.Column(db.Integer, default=0)
    auxiliary_documents_json = db.Column(db.Text, comment='JSON array com informações dos documentos auxiliares')
    benefits_spreadsheet_json = db.Column(db.Text, comment='JSON com nome e caminho da planilha de benefícios usada')

    # Metadados
    prompt_version_id = db.Column(db.Integer, db.ForeignKey('fap_review_prompt_versions.id'))
    reference_version_id = db.Column(db.Integer, db.ForeignKey('fap_review_reference_versions.id'))
    # Modelo efetivamente usado, gravado no momento da execução. Sem ele, a tela
    # de debug só podia chutar — e chutava 'gpt-4o-mini' enquanto o Sonnet
    # rodava (RPI-18). Execução anterior à coluna fica NULL e a tela diz
    # "não registrado": a configuração do escritório pode ter mudado desde
    # então, e inferir a partir dela recriaria o mesmo defeito.
    model_name = db.Column(db.String(100), comment='Modelo LLM usado nesta execução')
    # Quem fez a revisão. Vazia = o IntellexIA (agente do escritório, no
    # servidor). 'claude' = o Claude do usuário, na conversa, com as instruções
    # do Revisor; o IntellexIA só conferiu e gravou o resultado. Revisão do
    # Claude fica fora da pontuação e não envia a petição para aprovação
    # (fap_review_service.REVIEW_ORIGIN_CLAUDE).
    review_origin = db.Column(db.String(20), comment="Origem: vazia = IntellexIA; 'claude' = feita no Claude")

    # Análise comparativa (se houver duas versões)
    comparative_analysis = db.Column(db.Boolean, default=False, comment='True se análise comparativa')
    compared_document_path = db.Column(db.String(500), comment='Caminho da segunda versão da petição')

    # Resultados
    result_json = db.Column(db.Text, comment='JSON com resultado estruturado da análise')
    used_versions_json = db.Column(db.Text, comment='JSON com versões de prompt/referência usadas na execução')
    error_message = db.Column(db.Text)

    # Tokens e custo
    tokens_used = db.Column(db.Integer)
    cost_usd = db.Column(db.Numeric(10, 4))

    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)
    completed_at = db.Column(db.DateTime)

    law_firm = db.relationship('LawFirm')
    user = db.relationship('User')
    petition = db.relationship('FapReviewPetition', foreign_keys=[petition_id], back_populates='revisions')
    prompt_version = db.relationship('FapReviewPromptVersion')
    reference_version = db.relationship('FapReviewReferenceVersion')

    def __repr__(self):
        return f'<FapReviewExecution type={self.execution_type} status={self.status}>'


class FapReviewTrainingMessage(db.Model):
    """Mensagens do treinamento interativo do Revisor FAP.

    A sessão de conversa é uma ``FapReviewExecution`` com
    ``execution_type='training_chat'`` — assim ela entra na mesma lista, com o
    mesmo "Retomar" e a mesma coluna de versões gravadas que a comparação de
    documentos. As mensagens vêm para cá porque uma conversa longa não cabe no
    ``result_json`` (TEXT, 64 KB no MySQL); lá ficam só os ids das edições
    aceitas e recusadas.

    ``edits_json`` guarda as edições que a IA propôs NAQUELA mensagem, com o id
    estável ``"<message_id>-<posição>"`` que o aceite e a gravação usam.
    """
    __tablename__ = 'fap_review_training_messages'
    __table_args__ = (
        db.Index('ix_fap_review_training_messages_execution', 'execution_id', 'id'),
    )

    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)
    execution_id = db.Column(db.Integer, db.ForeignKey('fap_review_executions.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'))

    role = db.Column(db.String(20), nullable=False, comment='user, assistant')
    content = db.Column(db.Text, nullable=False)
    edits_json = db.Column(db.Text, comment='Edições propostas nesta mensagem (só assistant)')

    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False)

    execution = db.relationship('FapReviewExecution')
    user = db.relationship('User')

    def __repr__(self):
        return f'<FapReviewTrainingMessage execution={self.execution_id} role={self.role}>'


class FapReviewIgnoredFinding(db.Model):
    """Achados marcados como não úteis para não reaproveitar no histórico do documento."""
    __tablename__ = 'fap_review_ignored_findings'
    __table_args__ = (
        db.Index('ix_fap_review_ignored_findings_execution_id', 'source_execution_id'),
        db.Index('ix_fap_review_ignored_findings_created_by_id', 'created_by_id'),
        db.UniqueConstraint(
            'law_firm_id',
            'law_firm_document_identifier',
            'finding_fingerprint',
            name='uq_fap_review_ignored_findings_scope',
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)
    law_firm_document_identifier = db.Column(db.String(96), nullable=False, index=True)
    source_execution_id = db.Column(db.Integer, db.ForeignKey('fap_review_executions.id'), nullable=False)
    created_by_id = db.Column(db.Integer, db.ForeignKey('users.id'))

    finding_fingerprint = db.Column(db.String(64), nullable=False)
    finding_description = db.Column(db.Text)

    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)

    law_firm = db.relationship('LawFirm')
    source_execution = db.relationship('FapReviewExecution')
    created_by = db.relationship('User')

    def __repr__(self):
        return f'<FapReviewIgnoredFinding law_firm_id={self.law_firm_id} execution_id={self.source_execution_id}>'


class FapReviewAuxExtraction(db.Model):
    """Cache das extrações de documentos auxiliares do Revisor FAP, por hash do arquivo.

    A mesma CAT/CNIS reutilizada em revisões seguintes não paga nova chamada de IA.
    A extração depende da lista de benefícios-âncora (planilha), então o fingerprint
    das âncoras integra a chave — planilha diferente => extração nova.
    """
    __tablename__ = 'fap_review_aux_extractions'
    __table_args__ = (
        db.UniqueConstraint(
            'law_firm_id',
            'file_sha256',
            'extractor_model',
            'anchors_fingerprint',
            name='uq_fap_review_aux_extractions_scope',
        ),
        db.Index('ix_fap_review_aux_extractions_lookup', 'law_firm_id', 'file_sha256'),
    )

    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)
    file_sha256 = db.Column(db.String(64), nullable=False)
    file_name = db.Column(db.String(255))
    extractor_model = db.Column(db.String(100), nullable=False)
    anchors_fingerprint = db.Column(db.String(64), nullable=False, default='')
    extraction_json = db.Column(db.Text, nullable=False, comment='JSON com a extração estruturada do documento')
    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False)

    law_firm = db.relationship('LawFirm')

    def __repr__(self):
        return f'<FapReviewAuxExtraction file={self.file_name} sha={self.file_sha256[:8]}>'


class FapReviewFindingCheck(db.Model):
    """Pontos de atenção marcados como revisados pelo usuário (triagem por execução)."""
    __tablename__ = 'fap_review_finding_checks'
    __table_args__ = (
        db.UniqueConstraint(
            'execution_id',
            'finding_index',
            name='uq_fap_review_finding_checks_scope',
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)
    execution_id = db.Column(db.Integer, db.ForeignKey('fap_review_executions.id'), nullable=False, index=True)
    finding_index = db.Column(db.Integer, nullable=False)
    created_by_id = db.Column(db.Integer, db.ForeignKey('users.id'))

    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False)

    law_firm = db.relationship('LawFirm')
    execution = db.relationship('FapReviewExecution')
    created_by = db.relationship('User')

    def __repr__(self):
        return f'<FapReviewFindingCheck execution_id={self.execution_id} finding_index={self.finding_index}>'


class FapReviewAuditLog(db.Model):
    """Tabela fap_review_audit_logs - Log de auditoria de todas as alterações do módulo"""
    __tablename__ = 'fap_review_audit_logs'
    __table_args__ = (
        db.Index('ix_fap_review_audit_logs_law_firm_action', 'law_firm_id', 'action'),
        db.Index('ix_fap_review_audit_logs_user_id', 'user_id'),
    )

    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'))

    action = db.Column(db.String(100), nullable=False, comment='prompt_updated, reference_updated, revision_executed, etc')
    entity_type = db.Column(db.String(50), nullable=False, comment='prompt, reference, setting, execution')
    entity_id = db.Column(db.Integer)

    change_description = db.Column(db.Text)
    old_value = db.Column(db.Text)
    new_value = db.Column(db.Text)

    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False)

    law_firm = db.relationship('LawFirm')
    user = db.relationship('User')

    def __repr__(self):
        return f'<FapReviewAuditLog action={self.action} entity={self.entity_type}>'


# ── Documentos Gerados por IA ──────────────────────────────────────────────


class JudicialProcessGeneratedDocument(db.Model):
    """Tabela judicial_process_generated_documents — Container de documentos gerados por IA."""
    __tablename__ = 'judicial_process_generated_documents'

    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)
    process_id = db.Column(db.Integer, db.ForeignKey('judicial_processes.id'), nullable=False, index=True)
    created_by_id = db.Column(db.Integer, db.ForeignKey('users.id'), index=True)

    document_type = db.Column(db.String(60), nullable=False, index=True)
    # ex: 'impugnacao_contestacao', 'manifestacao', 'recurso_ordinario'
    title = db.Column(db.String(255), nullable=False)

    current_version_id = db.Column(
        db.Integer,
        db.ForeignKey('judicial_process_generated_document_versions.id', use_alter=True),
        nullable=True,
    )

    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)

    law_firm = db.relationship('LawFirm')
    process = db.relationship(
        'JudicialProcess',
        backref=db.backref('generated_documents', lazy='dynamic', cascade='all, delete-orphan'),
    )
    created_by = db.relationship('User', foreign_keys=[created_by_id])
    current_version = db.relationship(
        'JudicialProcessGeneratedDocumentVersion',
        foreign_keys=[current_version_id],
        post_update=True,
    )
    versions = db.relationship(
        'JudicialProcessGeneratedDocumentVersion',
        primaryjoin='JudicialProcessGeneratedDocument.id == JudicialProcessGeneratedDocumentVersion.generated_document_id',
        back_populates='generated_document',
        cascade='all, delete-orphan',
        order_by='JudicialProcessGeneratedDocumentVersion.version_number.asc()',
        foreign_keys='JudicialProcessGeneratedDocumentVersion.generated_document_id',
    )
    selections = db.relationship(
        'JudicialProcessGeneratedDocumentSelection',
        back_populates='generated_document',
        cascade='all, delete-orphan',
        order_by='JudicialProcessGeneratedDocumentSelection.id.asc()',
    )

    def __repr__(self):
        return f'<JudicialProcessGeneratedDocument {self.document_type} - Process {self.process_id}>'


class JudicialProcessGeneratedDocumentVersion(db.Model):
    """Tabela judicial_process_generated_document_versions — Versões de cada documento gerado."""
    __tablename__ = 'judicial_process_generated_document_versions'

    id = db.Column(db.Integer, primary_key=True)
    generated_document_id = db.Column(
        db.Integer,
        db.ForeignKey('judicial_process_generated_documents.id'),
        nullable=False,
        index=True,
    )
    created_by_id = db.Column(db.Integer, db.ForeignKey('users.id'), index=True)

    version_number = db.Column(db.Integer, nullable=False, default=1)
    content = db.Column(db.Text)  # markdown
    source = db.Column(db.String(20), default='ai_generated', index=True)
    # ai_generated | manually_edited

    generation_status = db.Column(db.String(20), default='pending', index=True)
    # pending | processing | completed | failed
    error_message = db.Column(db.Text)
    confirmed_documents_json = db.Column(db.JSON)  # {"reference_ids": [], "attachment_ids": []}; NULL = sem restrição

    model_used = db.Column(db.String(80))
    token_usage_json = db.Column(db.Text)
    prompt_used = db.Column(db.Text)
    internal_notes = db.Column(db.Text)

    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False)

    generated_document = db.relationship(
        'JudicialProcessGeneratedDocument',
        foreign_keys=[generated_document_id],
        back_populates='versions',
    )
    created_by = db.relationship('User', foreign_keys=[created_by_id])

    def __repr__(self):
        return f'<JudicialProcessGeneratedDocumentVersion v{self.version_number} doc={self.generated_document_id}>'


class JudicialProcessGeneratedDocumentSelection(db.Model):
    """Tabela judicial_process_generated_document_selections.

    Registra quais pares (benefício, tese) foram selecionados para geração do documento.
    legal_thesis_id pode ser NULL quando o benefício não possui tese vinculada.
    """
    __tablename__ = 'judicial_process_generated_document_selections'
    __table_args__ = (
        db.UniqueConstraint(
            'generated_document_id', 'benefit_id', 'legal_thesis_id',
            name='uq_jpgds_doc_benefit_thesis',
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    generated_document_id = db.Column(
        db.Integer,
        db.ForeignKey('judicial_process_generated_documents.id'),
        nullable=False,
        index=True,
    )
    benefit_id = db.Column(
        db.Integer,
        db.ForeignKey('judicial_process_benefits.id'),
        nullable=False,
        index=True,
    )
    legal_thesis_id = db.Column(
        db.Integer,
        db.ForeignKey('judicial_legal_theses.id'),
        nullable=True,
        index=True,
    )
    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False)

    generated_document = db.relationship(
        'JudicialProcessGeneratedDocument',
        back_populates='selections',
    )
    benefit = db.relationship('JudicialProcessBenefit')
    legal_thesis = db.relationship('JudicialLegalThesis')

    def __repr__(self):
        return (
            f'<JudicialProcessGeneratedDocumentSelection '
            f'doc={self.generated_document_id} benefit={self.benefit_id} thesis={self.legal_thesis_id}>'
        )

    def __repr__(self):
        return f'<JudicialProcessGeneratedDocumentVersion v{self.version_number} doc={self.generated_document_id}>'


class ImpugnacaoReferenceModel(db.Model):
    """Peça-modelo de impugnação usada como referência de estilo pelo agente gerador.

    Multi-tenant: sempre filtrar por law_firm_id.
    Coleção Qdrant separada da knowledge_base normal (configurada via env
    IMPUGNACAO_REFERENCES_COLLECTION).
    """
    __tablename__ = 'impugnacao_reference_models'

    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), index=True)

    title = db.Column(db.String(255), nullable=False)
    case_name = db.Column(db.String(255))
    trf_region = db.Column(db.String(10))         # 'TRF1'..'TRF6' ou vazio
    generation_mode = db.Column(db.String(1))     # 'A' (mérito) ou 'B' (defesa)
    quality_score = db.Column(db.Numeric(3, 2), default=Decimal('3.00'))

    process_number = db.Column(db.String(30))        # número CNJ da peça de origem
    orgao_julgador = db.Column(db.String(255))       # vara/órgão julgador de origem
    judge_name = db.Column(db.String(255))           # magistrado, quando identificado
    sections_json = db.Column(db.JSON)               # seções detectadas na ingestão

    file_hash = db.Column(db.String(64), index=True)             # SHA-256 do arquivo, dedup de importação
    source_drive_file_id = db.Column(db.String(80), index=True)  # origem no Drive
    source_theses_json = db.Column(db.JSON)                      # teses curadas vindas da planilha

    original_filename = db.Column(db.String(255))
    file_path = db.Column(db.String(500))
    file_size = db.Column(db.Integer)
    file_type = db.Column(db.String(20))

    qdrant_collection = db.Column(db.String(120))
    chunks_count = db.Column(db.Integer, default=0)
    thesis_catalog_ids = db.Column(db.JSON)

    status = db.Column(db.String(20), default='active', index=True)  # 'active' | 'archived'
    ingestion_status = db.Column(db.String(20), default='completed')  # 'processing' | 'completed' | 'failed'
    ingestion_error = db.Column(db.Text)
    notes = db.Column(db.Text)

    created_at = db.Column(db.DateTime, default=datetime.now)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)

    law_firm = db.relationship('LawFirm')
    user = db.relationship('User')
    chunks = db.relationship(
        'ImpugnacaoReferenceChunk',
        back_populates='reference',
        cascade='all, delete-orphan',
    )

    def __repr__(self):
        return f'<ImpugnacaoReferenceModel {self.id} {self.title}>'


class ImpugnacaoReferenceChunk(db.Model):
    """Chunk segmentado de uma peça-modelo, indexado no Qdrant."""
    __tablename__ = 'impugnacao_reference_chunks'

    id = db.Column(db.Integer, primary_key=True)
    reference_id = db.Column(
        db.Integer,
        db.ForeignKey('impugnacao_reference_models.id', ondelete='CASCADE'),
        nullable=False,
        index=True,
    )
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)

    section_kind = db.Column(db.String(60), index=True)
    thesis_catalog_id = db.Column(db.String(120))
    benefit_type = db.Column(db.String(10))

    qdrant_point_id = db.Column(db.String(64))
    chunk_chars = db.Column(db.Integer, default=0)
    order_in_doc = db.Column(db.Integer, default=0)
    preview_text = db.Column(db.Text)
    full_text = db.Column(db.Text)

    # Campos de jurisprudência (preenchidos apenas quando section_kind='jurisprudence')
    secao_origem = db.Column(db.String(60))
    # O extrator devolve listas concatenadas quando o trecho cita vários
    # precedentes ("AC x; AC y; ..."), por isso tribunal/processo/relator são largos.
    tribunal = db.Column(db.String(120))
    processo = db.Column(db.String(500))
    relator = db.Column(db.String(500))
    tipo_juris = db.Column(db.String(60))
    fundamento_principal = db.Column(db.Text)

    created_at = db.Column(db.DateTime, default=datetime.now)

    reference = db.relationship('ImpugnacaoReferenceModel', back_populates='chunks')
    law_firm = db.relationship('LawFirm')

    def __repr__(self):
        return f'<ImpugnacaoReferenceChunk ref={self.reference_id} kind={self.section_kind}>'


class ImpugnacaoImportJob(db.Model):
    """Job de importação em lote de peças-modelo a partir de planilha (Drive).

    Um por planilha enviada. Os candidatos parseados viram `ImpugnacaoImportItem`.
    """
    __tablename__ = 'impugnacao_import_jobs'

    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), index=True)

    original_filename = db.Column(db.String(255))
    file_path = db.Column(db.String(500))

    status = db.Column(db.String(20), default='draft')  # 'draft' | 'running' | 'completed' | 'failed'
    total_items = db.Column(db.Integer, default=0)
    error_message = db.Column(db.Text)

    created_at = db.Column(db.DateTime, default=datetime.now)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)
    started_at = db.Column(db.DateTime)
    finished_at = db.Column(db.DateTime)

    law_firm = db.relationship('LawFirm')
    user = db.relationship('User')
    items = db.relationship(
        'ImpugnacaoImportItem',
        back_populates='job',
        cascade='all, delete-orphan',
    )

    def __repr__(self):
        return f'<ImpugnacaoImportJob {self.id} status={self.status}>'


class ImpugnacaoImportItem(db.Model):
    """Peça candidata de um job de importação — uma linha por arquivo agrupado da planilha."""
    __tablename__ = 'impugnacao_import_items'

    id = db.Column(db.Integer, primary_key=True)
    job_id = db.Column(
        db.Integer,
        db.ForeignKey('impugnacao_import_jobs.id', ondelete='CASCADE'),
        nullable=False,
        index=True,
    )
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)

    row_number = db.Column(db.Integer)
    numero = db.Column(db.String(30))
    autora = db.Column(db.String(255))

    tribunal_raw = db.Column(db.String(60))
    trf_region = db.Column(db.String(10))          # 'TRF1'..'TRF6' normalizado
    orgao_julgador = db.Column(db.String(255))

    document_type_label = db.Column(db.String(120))

    drive_file_id = db.Column(db.String(80), index=True)
    drive_url = db.Column(db.String(500))

    theses_json = db.Column(db.JSON)                # teses curadas da planilha
    protocolado_at = db.Column(db.DateTime)

    selected = db.Column(db.Boolean, default=True)  # marcado para importar na tela
    status = db.Column(db.String(30), default='pending', index=True)
    # 'pending'|'downloading'|'indexing'|'completed'|'skipped_duplicate'|'skipped_by_user'|'failed'
    error_message = db.Column(db.Text)
    file_hash = db.Column(db.String(64), index=True)

    reference_id = db.Column(
        db.Integer,
        db.ForeignKey('impugnacao_reference_models.id'),
        nullable=True,
        index=True,
    )

    created_at = db.Column(db.DateTime, default=datetime.now)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)

    job = db.relationship('ImpugnacaoImportJob', back_populates='items')
    reference = db.relationship('ImpugnacaoReferenceModel')

    def __repr__(self):
        return f'<ImpugnacaoImportItem {self.id} job={self.job_id} status={self.status}>'


class McpOAuthClient(db.Model):
    """Tabela mcp_oauth_clients - Clientes OAuth registrados via Dynamic Client Registration (MCP)."""
    __tablename__ = 'mcp_oauth_clients'

    id = db.Column(db.Integer, primary_key=True)
    client_id = db.Column(db.String(255), nullable=False, unique=True, index=True)
    client_info_json = db.Column(db.Text, nullable=False)  # OAuthClientInformationFull serializado

    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)

    def __repr__(self):
        return f'<McpOAuthClient client_id={self.client_id}>'


class McpOAuthToken(db.Model):
    """Tabela mcp_oauth_tokens - Access/refresh tokens emitidos pelo servidor MCP OAuth."""
    __tablename__ = 'mcp_oauth_tokens'

    id = db.Column(db.Integer, primary_key=True)
    token = db.Column(db.String(255), nullable=False, unique=True, index=True)
    token_type = db.Column(db.String(20), nullable=False)  # 'access' | 'refresh'
    client_id = db.Column(db.String(255), nullable=False, index=True)

    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)

    claims_json = db.Column(db.Text)   # snapshot: user_id, law_firm_id, email, name, role, modules
    scopes_json = db.Column(db.Text)   # lista de scopes

    expires_at = db.Column(db.Integer)  # epoch em segundos; NULL = sem expiração
    revoked = db.Column(db.Boolean, default=False, nullable=False)
    pair_token = db.Column(db.String(255), index=True)  # token par (access<->refresh) para revogação conjunta

    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False)

    user = db.relationship('User')
    law_firm = db.relationship('LawFirm')

    def __repr__(self):
        return f'<McpOAuthToken type={self.token_type} user_id={self.user_id} revoked={self.revoked}>'


class ApiToken(db.Model):
    """Tabela api_tokens - Token pessoal da API do IntellexIA (``/api/v1``).

    O token em si é mostrado uma vez, na criação; aqui fica só o SHA-256 e os
    4 últimos caracteres para a pessoa reconhecê-lo na tela. O escritório e as
    permissões vêm do usuário dono, conferidos a cada requisição. Ver
    ``api_token_service``.
    """
    __tablename__ = 'api_tokens'

    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), nullable=False, index=True)

    name = db.Column(db.String(100), nullable=False)
    token_hash = db.Column(db.String(64), nullable=False, unique=True)
    last4 = db.Column(db.String(4), nullable=False)

    expires_at = db.Column(db.DateTime, nullable=True)       # UTC; NULL = sem validade
    revoked_at = db.Column(db.DateTime, nullable=True)       # UTC
    revoked_by_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='SET NULL'), nullable=True)

    created_at = db.Column(db.DateTime, nullable=False)      # UTC
    last_used_at = db.Column(db.DateTime, nullable=True)     # UTC
    last_used_ip = db.Column(db.String(45), nullable=True)

    user = db.relationship('User', foreign_keys=[user_id], passive_deletes=True)

    def __repr__(self):
        return f'<ApiToken id={self.id} user_id={self.user_id} final={self.last4}>'


class FapReviewDraft(db.Model):
    """Tabela fap_review_drafts - Resultado de uma revisão feita no Claude, conferido e ainda não gravado.

    O Claude revisa na conversa e manda o JSON para conferência: o IntellexIA
    passa o mesmo parse e o mesmo saneador do agente e guarda o resultado aqui.
    É isto que o Claude mostra ao usuário e, se ele disser que sim, o que vira
    a revisão no histórico — o gravado é o mostrado, sem o Claude reescrever o
    JSON. Guarda só o resultado, nunca a petição; vence em 24 h.
    """
    __tablename__ = 'fap_review_drafts'

    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), nullable=False, index=True)

    mode = db.Column(db.String(20), nullable=False, comment='revisao ou comparacao')
    petition_id = db.Column(db.Integer, db.ForeignKey('fap_review_petitions.id', ondelete='SET NULL'),
                            nullable=True, comment='Petição para a qual o resultado foi conferido')
    identifier = db.Column(db.String(96), nullable=True, comment='Id Wrike informado na conferência')

    result_json = db.Column(db.Text, nullable=False, comment='PetitionReviewResult saneado')
    used_versions_json = db.Column(db.Text, comment='Versões de prompt/referência ativas na conferência')

    created_at = db.Column(db.DateTime, nullable=False)      # UTC
    expires_at = db.Column(db.DateTime, nullable=False)      # UTC
    saved_execution_id = db.Column(db.Integer, db.ForeignKey('fap_review_executions.id', ondelete='SET NULL'),
                                   nullable=True)
    saved_at = db.Column(db.DateTime, nullable=True)         # UTC

    user = db.relationship('User', foreign_keys=[user_id], passive_deletes=True)
    petition = db.relationship('FapReviewPetition', foreign_keys=[petition_id])

    def __repr__(self):
        return f'<FapReviewDraft id={self.id} mode={self.mode}>'


class PromptLibraryItem(db.Model):
    """Tabela prompt_library_items - Prompt, agente ou skill da Biblioteca de IA.

    Pessoal (só o dono vê) ou do escritório. O ``slug`` é o nome do comando no
    Claude (``meu_<tipo>_<slug>`` / ``escritorio_<tipo>_<slug>``). Os campos a preencher são
    lidos do ``corpo`` (``{{campo}}``), nunca guardados à parte. Ver
    ``prompt_library_service``.
    """
    __tablename__ = 'prompt_library_items'
    __table_args__ = (
        db.UniqueConstraint('law_firm_id', 'slug', name='uq_prompt_library_firm_slug'),
    )

    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)
    owner_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='SET NULL'), nullable=True, index=True)

    tipo = db.Column(db.String(10), nullable=False, default='prompt')            # prompt | agente | skill
    titulo = db.Column(db.String(200), nullable=False)
    slug = db.Column(db.String(80), nullable=False)
    descricao = db.Column(db.String(1024), nullable=True)                        # "quando usar"
    corpo = db.Column(db.Text(16777215), nullable=False)                         # MEDIUMTEXT
    anexos_json = db.Column(db.Text(16777215), nullable=True)                    # [{"nome", "conteudo"}]
    area = db.Column(db.String(30), nullable=False, default='geral')
    usa_intellexia = db.Column(db.Boolean, nullable=False, default=False)
    # Ferramentas citadas no texto que o item NÃO usa (JSON). NULL = automático:
    # fica de fora a citada só em frase de proibição ("não chame X").
    ferramentas_ignoradas = db.Column(db.Text, nullable=True)
    visibilidade = db.Column(db.String(12), nullable=False, default='pessoal')   # pessoal | escritorio

    recomendado = db.Column(db.Boolean, nullable=False, default=False)
    recomendado_por_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='SET NULL'), nullable=True)

    versao = db.Column(db.Integer, nullable=False, default=1)
    usos = db.Column(db.Integer, nullable=False, default=0)

    arquivado_em = db.Column(db.DateTime, nullable=True)                         # UTC
    created_at = db.Column(db.DateTime, nullable=False)                          # UTC
    updated_at = db.Column(db.DateTime, nullable=False)                          # UTC

    owner = db.relationship('User', foreign_keys=[owner_id], passive_deletes=True)

    def __repr__(self):
        return f'<PromptLibraryItem id={self.id} slug={self.slug} {self.visibilidade}>'


class PromptLibraryVersion(db.Model):
    """Tabela prompt_library_versions - Uma linha por versão salva de um item da biblioteca."""
    __tablename__ = 'prompt_library_versions'

    id = db.Column(db.Integer, primary_key=True)
    item_id = db.Column(db.Integer, db.ForeignKey('prompt_library_items.id', ondelete='CASCADE'),
                        nullable=False, index=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)
    versao = db.Column(db.Integer, nullable=False)
    titulo = db.Column(db.String(200), nullable=False)
    descricao = db.Column(db.String(1024), nullable=True)
    corpo = db.Column(db.Text(16777215), nullable=False)
    anexos_json = db.Column(db.Text(16777215), nullable=True)
    github_commit_sha = db.Column(db.String(40), nullable=True)                  # commit do GitHub que originou a versão
    nota = db.Column(db.String(200), nullable=True)
    editado_por_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='SET NULL'), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False)                          # UTC

    editado_por = db.relationship('User', foreign_keys=[editado_por_id], passive_deletes=True)


class PromptLibraryGithub(db.Model):
    """Tabela prompt_library_github - Ligação de uma skill do escritório com sua pasta no GitHub."""
    __tablename__ = 'prompt_library_github'
    __table_args__ = (
        db.UniqueConstraint('law_firm_id', 'pasta', name='uq_prompt_library_github_firm_pasta'),
    )

    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)
    item_id = db.Column(db.Integer, db.ForeignKey('prompt_library_items.id', ondelete='CASCADE'),
                        nullable=False, unique=True)
    pasta = db.Column(db.String(64), nullable=True)                              # vazio enquanto pedido de skill nova
    arquivos_json = db.Column(db.Text, nullable=True)
    frontmatter_bruto = db.Column(db.Text, nullable=True)
    commit_sha = db.Column(db.String(40), nullable=True)
    versao_publicada = db.Column(db.Integer, nullable=True)
    estado = db.Column(db.String(12), nullable=False, default='ok')              # ok|pendente|conflito|erro|desligado
    mensagem = db.Column(db.String(500), nullable=True)
    sincronizado_em = db.Column(db.DateTime, nullable=True)                      # UTC

    pedido_estado = db.Column(db.String(12), nullable=False, default='nenhum')   # nenhum|aguardando|recusado|superado
    pedido_por_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='SET NULL'), nullable=True)
    decidido_por_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='SET NULL'), nullable=True)
    pedido_em = db.Column(db.DateTime, nullable=True)                            # UTC
    decidido_em = db.Column(db.DateTime, nullable=True)                          # UTC
    motivo_recusa = db.Column(db.String(1000), nullable=True)

    item = db.relationship('PromptLibraryItem', foreign_keys=[item_id], passive_deletes=True)

    def __repr__(self):
        return f'<PromptLibraryGithub item={self.item_id} pasta={self.pasta} {self.estado}>'


class PromptLibraryGithubControle(db.Model):
    """Tabela prompt_library_github_controle - Última rodada de sincronização por escritório."""
    __tablename__ = 'prompt_library_github_controle'

    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), primary_key=True)
    head = db.Column(db.String(40), nullable=True)
    rodada_em = db.Column(db.DateTime, nullable=True)                            # UTC
    mensagem = db.Column(db.String(500), nullable=True)


class PromptLibraryFavorite(db.Model):
    """Tabela prompt_library_favorites - Estrela de um usuário num item da biblioteca."""
    __tablename__ = 'prompt_library_favorites'

    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), primary_key=True)
    item_id = db.Column(db.Integer, db.ForeignKey('prompt_library_items.id', ondelete='CASCADE'),
                        primary_key=True, index=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)
    created_at = db.Column(db.DateTime, nullable=False)                          # UTC


class NotificationSetting(db.Model):
    """Tabela notification_settings - Configuração de notificações por escritório.

    Uma linha por (escritório, tipo de notificação). Novos tipos de notificação
    reaproveitam a tabela — não precisam de schema novo.
    """
    __tablename__ = 'notification_settings'
    __table_args__ = (
        db.UniqueConstraint('law_firm_id', 'notification_type',
                            name='uq_notification_settings_firm_type'),
    )

    TYPE_FAP_DIGEST = 'fap_digest'
    TYPE_COMMUNICATIONS_DIGEST = 'communications_digest'
    TYPE_RADAR_DIGEST = 'radar_digest'
    # Evento: disparado pelo script de sync das procurações, não pelo cron horário.
    TYPE_PROCURACOES_ALERT = 'procuracoes_alert'
    TYPE_PROCURACOES_DIGEST = 'procuracoes_digest'
    TYPE_DOU_DIGEST = 'dou_digest'

    FREQUENCY_DAILY = 'daily'
    FREQUENCY_WEEKLY = 'weekly'

    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)
    notification_type = db.Column(db.String(50), nullable=False, index=True)

    is_enabled = db.Column(db.Boolean, default=False, nullable=False)
    frequency = db.Column(db.String(20), default=FREQUENCY_DAILY, nullable=False)
    send_hour = db.Column(db.Integer, default=8, nullable=False)      # 0-23, horário de São Paulo
    send_weekday = db.Column(db.Integer, default=0, nullable=False)   # 0=segunda ... 6=domingo (só weekly)

    recipients_json = db.Column(db.Text)      # lista de e-mails
    last_sent_at = db.Column(db.DateTime)     # UTC; marca a janela do "desde o último envio"

    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now, nullable=False)

    law_firm = db.relationship('LawFirm')

    def get_recipients(self):
        """Lista de destinatários (sempre uma lista, mesmo com JSON inválido)."""
        import json as _json
        if not self.recipients_json:
            return []
        try:
            data = _json.loads(self.recipients_json)
        except (TypeError, ValueError):
            return []
        return [str(e).strip() for e in data if str(e or '').strip()] if isinstance(data, list) else []

    def set_recipients(self, recipients):
        import json as _json
        self.recipients_json = _json.dumps(list(recipients or []), ensure_ascii=False)

    def __repr__(self):
        return (f'<NotificationSetting type={self.notification_type} '
                f'law_firm_id={self.law_firm_id} enabled={self.is_enabled}>')


class UserMcpCall(db.Model):
    """Tabela user_mcp_calls - Uso do MCP por usuário, agregado por dia.

    Mesmo molde de ``user_page_visits``: uma linha por (usuário, função, dia
    em São Paulo), incrementada pelo middleware do servidor MCP a cada chamada.
    ``kind`` separa ferramenta (``tool``) de comando pronto (``prompt``).
    **Os argumentos da chamada não são gravados** — trazem CPF, texto de
    petição, nomes; para auditoria de uso basta saber o quê, quando e se deu
    certo.
    """
    __tablename__ = 'user_mcp_calls'

    KIND_TOOL = 'tool'
    KIND_PROMPT = 'prompt'

    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), nullable=False)

    kind = db.Column(db.String(10), nullable=False, default=KIND_TOOL)
    name = db.Column(db.String(100), nullable=False)
    call_date = db.Column(db.Date, nullable=False)          # dia em America/Sao_Paulo
    calls = db.Column(db.Integer, nullable=False, default=0)
    errors = db.Column(db.Integer, nullable=False, default=0)
    total_ms = db.Column(db.BigInteger, nullable=False, default=0)
    last_called_at = db.Column(db.DateTime, nullable=False)  # UTC
    last_error = db.Column(db.String(255))

    __table_args__ = (
        db.UniqueConstraint('user_id', 'kind', 'name', 'call_date', name='uq_user_mcp_calls_user_name_date'),
        db.Index('ix_user_mcp_calls_firm_date', 'law_firm_id', 'call_date'),
    )

    def __repr__(self):
        return f'<UserMcpCall user_id={self.user_id} {self.kind}:{self.name} {self.call_date} calls={self.calls}>'


class UserPageVisit(db.Model):
    """Tabela user_page_visits - Agregado diário de telas acessadas por usuário.

    Uma linha por (user_id, endpoint, visit_date); o middleware incrementa
    `hits` no mesmo commit que já atualiza User.last_activity.
    """
    __tablename__ = 'user_page_visits'

    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)

    endpoint = db.Column(db.String(150), nullable=False)
    visit_date = db.Column(db.Date, nullable=False)      # dia em America/Sao_Paulo
    hits = db.Column(db.Integer, nullable=False, default=1)
    last_seen_at = db.Column(db.DateTime, nullable=False, default=datetime.now)

    user = db.relationship('User')

    __table_args__ = (
        db.UniqueConstraint('user_id', 'endpoint', 'visit_date', name='uq_user_page_visits_user_endpoint_date'),
        db.Index('ix_user_page_visits_firm_date', 'law_firm_id', 'visit_date'),
    )

    def __repr__(self):
        return f'<UserPageVisit user_id={self.user_id} endpoint={self.endpoint} date={self.visit_date} hits={self.hits}>'


class ProcessCommunication(db.Model):
    """Tabela process_communications - Comunicações do Monitoramento de Processos.

    Dado bruto e imutável vindo de uma fonte externa. Hoje a única fonte é o
    Comunica PJe/DJEN; ``source`` identifica a origem e permite plugar novas
    fontes no futuro (basta nova constante SOURCE_* + rótulo em SOURCE_LABELS).
    Deduplicação pelo ``hash`` da fonte (unique por escritório): mesmo hash →
    UPDATE, não INSERT. O payload completo fica em ``raw_json`` para
    resiliência a mudanças de schema da fonte.
    """
    __tablename__ = 'process_communications'

    # Fontes de informação conhecidas — novas fontes: adicionar constante e rótulo
    SOURCE_COMUNICA_PJE = 'comunica_pje'
    SOURCE_LABELS = {
        SOURCE_COMUNICA_PJE: 'DJEN (Comunica PJe)',
    }
    __table_args__ = (
        db.UniqueConstraint('law_firm_id', 'hash', name='uq_process_communications_firm_hash'),
        db.Index('ix_process_communications_firm_data', 'law_firm_id', 'data_disponibilizacao'),
        db.Index('ix_process_communications_firm_numero', 'law_firm_id', 'numero_processo'),
    )

    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)
    judicial_process_id = db.Column(db.Integer, db.ForeignKey('judicial_processes.id'), index=True)
    matched_lawyer_id = db.Column(db.Integer, db.ForeignKey('lawyers.id'), index=True)  # qual OAB trouxe

    # Identificação na API
    # Fonte da informação (ver SOURCE_LABELS) — extensível a novas origens
    source = db.Column(db.String(30), nullable=False, default=SOURCE_COMUNICA_PJE, index=True)

    # Cache da explicação da IA (CommunicationExplainerAgent) — o teor é imutável,
    # então a análise é gerada uma única vez: {'generated_at', 'model', 'data': {...}}
    analysis_json = db.Column(db.JSON)

    comunica_id = db.Column(db.BigInteger)         # campo "id" da API
    hash = db.Column(db.String(64), nullable=False)

    # Metadados da comunicação
    sigla_tribunal = db.Column(db.String(20), index=True)
    tipo_comunicacao = db.Column(db.String(100), index=True)
    tipo_documento = db.Column(db.String(255))
    nome_orgao = db.Column(db.String(255))
    nome_classe = db.Column(db.String(255))
    codigo_classe = db.Column(db.String(20))
    meio = db.Column(db.String(20))
    data_disponibilizacao = db.Column(db.Date, index=True)

    # Processo (dígitos para matching + máscara para exibição)
    numero_processo = db.Column(db.String(25), index=True)
    numero_processo_mascara = db.Column(db.String(30))

    # Conteúdo
    texto = db.Column(db.Text(16777215))           # inteiro teor — MEDIUMTEXT: sentenças passam de 64 KB
    link = db.Column(db.Text)                      # documento original no PJe
    destinatarios_json = db.Column(db.JSON)
    advogados_json = db.Column(db.JSON)
    raw_json = db.Column(db.JSON)                  # payload completo da API

    # Controle de leitura
    read_at = db.Column(db.DateTime)
    read_by_user_id = db.Column(db.Integer, db.ForeignKey('users.id'))

    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)

    law_firm = db.relationship('LawFirm')
    judicial_process = db.relationship('JudicialProcess', backref=db.backref(
        'communications', order_by='ProcessCommunication.data_disponibilizacao.desc()'))
    matched_lawyer = db.relationship('Lawyer')
    read_by_user = db.relationship('User', foreign_keys=[read_by_user_id])

    @property
    def is_read(self):
        return self.read_at is not None

    def __repr__(self):
        return f'<ProcessCommunication {self.hash} - {self.numero_processo}>'


class ProcessDeadline(db.Model):
    """Tabela process_deadlines - Prazos e audiências do Painel de Processos.

    Unifica prazos processuais e audiências (``kind``). Pode nascer manual ou
    derivado de uma intimação do Monitoramento de Processos (``origin`` +
    ``communication_id``). Fonte única de leitura: process_deadline_service.
    """
    __tablename__ = 'process_deadlines'
    __table_args__ = (
        db.Index('ix_process_deadlines_firm_status_due', 'law_firm_id', 'status', 'due_date'),
    )

    KIND_PRAZO = 'prazo'
    KIND_AUDIENCIA = 'audiencia'
    STATUS_PENDING = 'pending'
    STATUS_DONE = 'done'

    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)
    process_id = db.Column(db.Integer, db.ForeignKey('judicial_processes.id'), nullable=False, index=True)

    kind = db.Column(db.String(20), nullable=False, default=KIND_PRAZO)
    title = db.Column(db.String(255), nullable=False)
    due_date = db.Column(db.Date, nullable=False, index=True)
    due_time = db.Column(db.Time)            # audiências
    location = db.Column(db.String(255))     # audiências

    origin = db.Column(db.String(20), nullable=False, default='manual')  # manual | communication
    communication_id = db.Column(db.Integer, db.ForeignKey('process_communications.id'), index=True)
    responsible_user_id = db.Column(db.Integer, db.ForeignKey('users.id'), index=True)

    status = db.Column(db.String(20), nullable=False, default=STATUS_PENDING)
    done_at = db.Column(db.DateTime)
    done_by_user_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    notes = db.Column(db.Text)

    created_by_user_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)

    process = db.relationship('JudicialProcess', backref=db.backref('deadlines', lazy='dynamic'))
    communication = db.relationship('ProcessCommunication')
    responsible_user = db.relationship('User', foreign_keys=[responsible_user_id])
    done_by_user = db.relationship('User', foreign_keys=[done_by_user_id])
    created_by_user = db.relationship('User', foreign_keys=[created_by_user_id])

    def __repr__(self):
        return f'<ProcessDeadline {self.id} {self.kind} {self.due_date}>'


class ProcessDatajudSnapshot(db.Model):
    """Tabela process_datajud_snapshots - Cache da movimentação DataJud por processo.

    Uma linha por processo (upsert). ``payload_json`` guarda o JSON já
    normalizado (instancias/movimentos) que a aba DataJud renderiza — a tela
    nunca reprocessa o formato cru da API. Atualização: sob demanda (botão
    Atualizar / primeira visita) ou pelo cron scripts/sync_datajud_snapshots.py.
    Fonte única de leitura/escrita: datajud_snapshot_service.
    """
    __tablename__ = 'process_datajud_snapshots'
    __table_args__ = (
        db.UniqueConstraint('law_firm_id', 'process_id', name='uq_process_datajud_snapshots_firm_process'),
    )

    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)
    process_id = db.Column(db.Integer, db.ForeignKey('judicial_processes.id'), nullable=False, index=True)

    payload_json = db.Column(db.JSON)
    fetched_at = db.Column(db.DateTime, index=True)
    last_movement_at = db.Column(db.DateTime, index=True)
    fetch_status = db.Column(db.String(20), nullable=False, default='ok')  # ok | error
    last_error = db.Column(db.Text)

    # "Ciente" do radar: movimentações até este instante já foram vistas/tratadas;
    # um movimento mais novo que o ciente volta a aparecer no radar.
    movement_ack_at = db.Column(db.DateTime)
    movement_ack_user_id = db.Column(db.Integer, db.ForeignKey('users.id'))

    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)

    process = db.relationship('JudicialProcess', backref=db.backref('datajud_snapshot', uselist=False))

    def __repr__(self):
        return f'<ProcessDatajudSnapshot process={self.process_id} fetched={self.fetched_at}>'


class AiModelSetting(db.Model):
    """Tabela ai_model_settings - Modelo de IA por agente e por escritório.

    Uma linha por (law_firm_id, agent_key) configurado; sem linha, o agente
    usa o padrão do sistema (env/config) — comportamento idêntico ao anterior.
    Registry de agentes configuráveis e resolução do modelo efetivo:
    app/services/ai_model_settings_service.py — agente novo entra no registry,
    sem schema novo.
    """
    __tablename__ = 'ai_model_settings'
    __table_args__ = (
        db.UniqueConstraint('law_firm_id', 'agent_key', name='uq_ai_model_settings_firm_agent'),
    )

    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)
    agent_key = db.Column(db.String(100), nullable=False, index=True)
    model_name = db.Column(db.String(150), nullable=False)

    updated_by_user_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)

    law_firm = db.relationship('LawFirm')
    updated_by_user = db.relationship('User')

    def __repr__(self):
        return f'<AiModelSetting {self.agent_key}={self.model_name} firm={self.law_firm_id}>'


class CommunicationSyncState(db.Model):
    """Tabela communication_sync_states - Marca d'água da sincronização por advogado.

    Uma linha por (law_firm_id, lawyer_id). Falha de sincronização **não** avança
    ``last_synced_date`` — a próxima execução tenta o mesmo período de novo
    (mesmo contrato do notification_service).
    """
    __tablename__ = 'communication_sync_states'
    __table_args__ = (
        db.UniqueConstraint('law_firm_id', 'lawyer_id', name='uq_communication_sync_states_firm_lawyer'),
    )

    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)
    lawyer_id = db.Column(db.Integer, db.ForeignKey('lawyers.id'), nullable=False, index=True)

    last_synced_date = db.Column(db.Date)          # até que data (inclusive) já sincronizou com sucesso
    last_run_at = db.Column(db.DateTime)
    last_error = db.Column(db.Text)

    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)

    law_firm = db.relationship('LawFirm')
    lawyer = db.relationship('Lawyer')

    def __repr__(self):
        return f'<CommunicationSyncState lawyer_id={self.lawyer_id} last={self.last_synced_date}>'


class DouEdition(db.Model):
    """Tabela dou_editions - uma edição do DOU por (data, seção).

    **Sem law_firm_id, deliberadamente.** O DOU é dado público federal, byte a
    byte idêntico para todo escritório: replicá-lo por tenant duplicaria ~32 GB
    por ano por escritório sem proteger sigilo nenhum. É um catálogo público
    compartilhado. O que for específico de escritório em fases futuras
    (watchlist, marcação de leitura) entra em tabela própria, com law_firm_id.
    """
    __tablename__ = 'dou_editions'

    # Seções do XML: as terminadas em E são as edições extras, arquivos separados
    XML_SECTIONS = ('DO1', 'DO2', 'DO3', 'DO1E', 'DO2E', 'DO3E')
    # Seções do PDF assinado (minúsculas na URL) — o PDF já contempla as extras
    PDF_SECTIONS = ('do1', 'do2', 'do3')
    SECTION_LABELS = {
        'DO1': 'Seção 1 — Atos Normativos',
        'DO2': 'Seção 2 — Pessoal',
        'DO3': 'Seção 3 — Contratos e Licitações',
        'DO1E': 'Seção 1 — Edição Extra',
        'DO2E': 'Seção 2 — Edição Extra',
        'DO3E': 'Seção 3 — Edição Extra',
    }
    # Só o assunto do caderno, sem o prefixo "Seção N" — na tela o número já
    # aparece no chip ao lado, e repeti-lo rouba espaço da informação.
    SECTION_SUBJECTS = {
        'DO1': 'Atos normativos',
        'DO2': 'Pessoal',
        'DO3': 'Contratos e licitações',
        'DO1E': 'Atos normativos · extra',
        'DO2E': 'Pessoal · extra',
        'DO3E': 'Contratos · extra',
    }

    STATUS_PENDING = 'pending'
    STATUS_DOWNLOADED = 'downloaded'
    STATUS_PARSED = 'parsed'
    STATUS_NOT_PUBLISHED = 'not_published'
    STATUS_ERROR = 'error'

    __table_args__ = (
        db.UniqueConstraint('data_publicacao', 'secao', name='uq_dou_editions_data_secao'),
        db.Index('ix_dou_editions_data_secao', 'data_publicacao', 'secao'),
    )

    id = db.Column(db.Integer, primary_key=True)
    data_publicacao = db.Column(db.Date, nullable=False, index=True)
    secao = db.Column(db.String(10), nullable=False, index=True)

    qtd_materias = db.Column(db.Integer, default=0, nullable=False)

    zip_path = db.Column(db.String(500))        # relativo: uploads/dou/YYYY/MM/DD/...
    zip_bytes = db.Column(db.BigInteger)
    content_signature = db.Column(db.String(64))  # SHA-256 do ZIP — detecta republicação

    pdf_path = db.Column(db.String(500))        # nulo nas seções *E (o PDF cobre as extras)
    pdf_bytes = db.Column(db.BigInteger)
    pdf_purged_at = db.Column(db.DateTime)      # marcado quando a retenção poda o PDF

    status = db.Column(db.String(20), nullable=False, default=STATUS_PENDING, index=True)
    error_message = db.Column(db.Text)

    baixado_em = db.Column(db.DateTime)
    processado_em = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)

    articles = db.relationship(
        'DouArticle', back_populates='edition',
        cascade='all, delete-orphan', passive_deletes=True,
    )

    @property
    def secao_label(self):
        return self.SECTION_LABELS.get(self.secao, self.secao)

    @property
    def secao_assunto(self):
        """'Atos normativos' — o assunto do caderno, sem o prefixo 'Seção N'."""
        return self.SECTION_SUBJECTS.get(self.secao, self.secao)

    @property
    def secao_numero(self):
        """'DO1' → '1'; 'DO1E' → '1E'. O rótulo curto do chip na tela."""
        return (self.secao or '').replace('DO', '') or self.secao

    @property
    def pdf_disponivel(self):
        return bool(self.pdf_path) and not self.pdf_purged_at

    def __repr__(self):
        return f'<DouEdition {self.data_publicacao} {self.secao} status={self.status}>'


class DouArticle(db.Model):
    """Tabela dou_articles - uma matéria publicada no DOU.

    Sem law_firm_id pelo mesmo motivo de DouEdition. ``raw_xml`` guarda o
    <article> verbatim: se o parser mapear um campo errado, o dado não se perde
    — reprocessa a partir do banco, sem rebaixar do INLABS.
    """
    __tablename__ = 'dou_articles'

    # A unicidade espelha exatamente a chave usada no upsert da ingestão. Se
    # divergirem, o lookup não encontra a linha, tenta INSERT e a constraint
    # barra — derrubando a edição inteira. Foi o que aconteceu quando a
    # unicidade estava só no `hash`: uma matéria idêntica reaparecendo em outra
    # edição (republicação, suplemento) colidia globalmente.
    # O `hash` fica como índice simples: serve para detectar mudança de
    # conteúdo, não para identificar a matéria.
    __table_args__ = (
        db.UniqueConstraint('edition_id', 'art_id', 'id_materia',
                            name='uq_dou_articles_edition_materia'),
        db.Index('ix_dou_articles_pubdate_pubname', 'pub_date', 'pub_name'),
        db.Index('ix_dou_articles_hash', 'hash'),
    )

    id = db.Column(db.Integer, primary_key=True)
    edition_id = db.Column(
        db.Integer, db.ForeignKey('dou_editions.id', ondelete='CASCADE'),
        nullable=False, index=True,
    )

    # Chaves do INLABS
    art_id = db.Column(db.String(50), index=True)
    id_materia = db.Column(db.String(50), index=True)

    # Desnormalizados da edição, para filtro barato sem JOIN
    pub_name = db.Column(db.String(10), index=True)
    pub_date = db.Column(db.Date, index=True)

    edicao = db.Column(db.String(20))
    pagina = db.Column(db.String(20))           # como veio do XML, verbatim
    # Mesma página como inteiro, só para ordenar: a ordem de página é a ordem de
    # leitura do jornal, e ordenar pela coluna de texto daria 1, 101, 103, ..., 2.
    # Coluna própria (em vez de CAST na query) para o índice ser usável e para
    # não depender de sintaxe específica de MySQL ou SQLite.
    pagina_num = db.Column(db.Integer, index=True)
    pdf_page = db.Column(db.Text)               # URL da página no pesquisa.in.gov.br

    orgao_hierarquia = db.Column(db.String(500), index=True)   # artCategory
    identifica = db.Column(db.String(500))      # "PORTARIA Nº 1.234, DE ..."
    art_type = db.Column(db.String(100), index=True)
    art_class = db.Column(db.String(255))

    ementa = db.Column(db.Text)
    titulo = db.Column(db.Text)
    subtitulo = db.Column(db.Text)

    # Texto longo: o comprimento declarado faz o MySQL escolher LONGTEXT (o
    # TEXT padrão são 64 KB em bytes, e matéria de DOU passa disso com folga —
    # foi o que obrigou o ALTER de process_communications.texto no passado).
    texto = db.Column(db.Text(16777215))        # texto limpo, sem tags
    texto_html = db.Column(db.Text(16777215))   # conteúdo original de <Texto>
    raw_xml = db.Column(db.Text(16777215))      # o <article> inteiro, verbatim

    hash = db.Column(db.String(64), nullable=False)

    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)

    edition = db.relationship('DouEdition', back_populates='articles')

    def __repr__(self):
        return f'<DouArticle {self.pub_name} {self.pub_date} {self.identifica!r}>'


class DouClientAlert(db.Model):
    """Tabela dou_client_alerts - matéria do DOU que cita CNPJ de cliente.

    **Exceção à exceção do multi-tenancy**: ``dou_editions`` e ``dou_articles``
    não têm ``law_firm_id`` porque o DOU é catálogo público federal. O alerta é
    o contrário — ele nasce do cruzamento com a carteira de clientes, que é do
    escritório, e por isso carrega o tenant como qualquer tabela de negócio.

    A unidade é a **matéria**, nunca o par (cliente, matéria). Um edital do
    CRPS cita 52 clientes de uma vez; por par, o mesmo documento viraria 52
    linhas na tela e 52 no e-mail. Medido no acervo de 7 dias: 41 alertas por
    matéria contra 1.333 por par — 32x. Os clientes citados são o conteúdo do
    alerta, e ficam em ``DouClientAlertMatch``.

    Chave única ``(law_firm_id, article_id)``: reprocessar uma data atualiza a
    linha em vez de duplicar, mesma regra do upsert de matéria.

    Desde os alertas por palavra-chave a tabela guarda alerta que **não** é de
    cliente (``matches`` vazio, ``match_type`` nulo, ``rule_hits`` preenchido).
    O nome ``dou_client_alerts`` ficou: renomear em produção, com FK apontando
    para ela e a filha ``dou_client_alert_matches`` junto, é risco sem ganho
    visível. A matéria que casa CNPJ **e** regra continua sendo um alerta só,
    com dois motivos.
    """
    __tablename__ = 'dou_client_alerts'
    __table_args__ = (
        db.UniqueConstraint('law_firm_id', 'article_id',
                            name='uq_dou_client_alerts_firm_article'),
        db.Index('ix_dou_client_alerts_firm_status_date',
                 'law_firm_id', 'status', 'pub_date'),
    )

    # Triagem
    STATUS_NEW = 'novo'
    STATUS_READ = 'lido'

    # Como o CNPJ casou com a carteira
    MATCH_EXACT = 'exato'   # é o CNPJ cadastrado do cliente
    MATCH_ROOT = 'raiz'     # outro estabelecimento do mesmo grupo (8 dígitos)

    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'),
                            nullable=False, index=True)
    article_id = db.Column(db.Integer,
                           db.ForeignKey('dou_articles.id', ondelete='CASCADE'),
                           nullable=False, index=True)

    # Denormalizados da matéria: a tela agrupa por dia e filtra por seção, e
    # sem isso todo COUNT e todo ORDER BY exigiria juntar dou_articles.
    pub_date = db.Column(db.Date, index=True)
    pub_name = db.Column(db.String(10), index=True)

    # 'exato' quando ao menos um casamento é exato; 'raiz' quando todos são de
    # outra filial. É o que decide o selo da linha e o filtro. **Nulo** quando o
    # alerta veio só de regra de palavra-chave — não há CNPJ nenhum, e declarar
    # 'exato' ali poluiria o filtro e o contador da tela.
    match_type = db.Column(db.String(10), default=MATCH_EXACT)
    clients_count = db.Column(db.Integer, nullable=False, default=0)

    status = db.Column(db.String(20), nullable=False, default=STATUS_NEW, index=True)

    # A matéria traz decisão de recurso FAP para algum CNPJ do cliente. É o
    # alerta de maior valor do módulo — desfecho, não notícia — e por isso vira
    # coluna: badge, filtro e ordenação precisam dele sem abrir a tabela filha.
    tem_resultado = db.Column(db.Boolean, nullable=False, default=False, index=True)

    # A matéria casou alguma regra de palavra-chave do escritório. Denormalizado
    # pelo mesmo motivo que `tem_resultado`: filtro e chip sem abrir a filha.
    tem_regra = db.Column(db.Boolean, nullable=False, default=False, index=True)

    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)
    read_at = db.Column(db.DateTime)
    read_by_id = db.Column(db.Integer, db.ForeignKey('users.id'))

    article = db.relationship('DouArticle')
    read_by = db.relationship('User')
    matches = db.relationship('DouClientAlertMatch', back_populates='alert',
                              cascade='all, delete-orphan', lazy='selectin')
    rule_hits = db.relationship('DouAlertRuleHit', back_populates='alert',
                                cascade='all, delete-orphan', lazy='selectin')

    @property
    def regras_citadas(self):
        """As regras que fizeram esta matéria virar alerta, por nome."""
        return sorted((h.rule for h in self.rule_hits if h.rule),
                      key=lambda r: r.nome or '')

    @property
    def matches_ordenados(self):
        """Cliente cadastrado antes de filial do grupo, depois por nome."""
        return sorted(
            self.matches,
            key=lambda m: (m.match_type != self.MATCH_EXACT,
                           (m.client.name if m.client else ''), m.cnpj))

    @property
    def clientes_citados(self):
        """``[(cliente, tipo, qtd_estabelecimentos)]`` — um por cliente.

        Agrupado pelo **nome**, não pelo ``client_id``: a carteira tem um
        cadastro por estabelecimento, e o Santander sozinho ocupa dezenas deles
        com o mesmo nome. Por id, um edital que cita 31 filiais rendia três
        chips idênticos "BANCO SANTANDER (BRASIL) S.A." antes do "+21". A
        contagem de estabelecimentos vira sufixo do próprio chip.

        Um cliente com um casamento exato e outros por raiz conta como exato —
        o CNPJ cadastrado está lá, e é isso que decide o peso do alerta.
        """
        por_cliente = {}
        for m in self.matches:
            chave = (m.client.name if m.client and m.client.name
                     else m.client_id or m.cnpj)
            atual = por_cliente.get(chave)
            if atual is None:
                por_cliente[chave] = [m.client, m.match_type, 1]
            else:
                atual[2] += 1
                if m.match_type == self.MATCH_EXACT:
                    atual[1] = self.MATCH_EXACT
        return sorted(
            (tuple(v) for v in por_cliente.values()),
            key=lambda t: (t[1] != self.MATCH_EXACT, -t[2],
                           (t[0].name if t[0] else '')))

    @property
    def cnpj_destaque(self):
        """O CNPJ a grifar ao abrir a matéria — o do cliente cadastrado."""
        ordenados = self.matches_ordenados
        return ordenados[0].cnpj if ordenados else None

    @property
    def resultados(self):
        """``[(decisão, quantos estabelecimentos, é favorável)]``, do maior.

        Um edital traz a decisão de dezenas de estabelecimentos de uma vez;
        listar uma por uma seria ilegível e a contagem é o que responde a
        pergunta — "quantos caíram?".
        """
        contagem, favoravel = {}, {}
        for m in self.matches:
            if not m.resultado:
                continue
            contagem[m.resultado] = contagem.get(m.resultado, 0) + 1
            favoravel[m.resultado] = m.resultado_favoravel
        return sorted(
            ((decisao, qtd, favoravel[decisao]) for decisao, qtd in contagem.items()),
            key=lambda t: (not t[2], -t[1], t[0]))

    @property
    def tem_favoravel(self):
        """Algum estabelecimento teve deferimento — a notícia boa da lista."""
        return any(fav for _, _, fav in self.resultados)

    @property
    def pagina_no_diario(self):
        """A página da folha assinada, ou None quando não dá para abri-la.

        Precisa das duas coisas: a matéria dizer em que página está e a seção
        ter o PDF assinado em disco. Sem uma delas o leitor devolveria 404 —
        as seções extras (DO*E) nunca têm PDF próprio, e a edição do dia às
        vezes ainda não teve o dele baixado.
        """
        artigo = self.article
        if not (artigo and artigo.pagina_num):
            return None
        edicao = artigo.edition
        return artigo.pagina_num if (edicao and edicao.pdf_disponivel) else None

    def __repr__(self):
        return (f'<DouClientAlert firm={self.law_firm_id} art={self.article_id} '
                f'{self.match_type} x{self.clients_count}>')


class DouClientAlertMatch(db.Model):
    """Tabela dou_client_alert_matches - um cliente citado por uma matéria.

    Tabela filha e não uma coluna JSON no alerta: é ela que responde "todos os
    alertas deste cliente", e JSON no MySQL não indexa. O volume é pequeno —
    190 linhas por dia no pior caso medido, o do edital de lista.
    """
    __tablename__ = 'dou_client_alert_matches'
    __table_args__ = (
        db.UniqueConstraint('alert_id', 'cnpj', name='uq_dou_alert_matches_alert_cnpj'),
        db.Index('ix_dou_alert_matches_firm_client', 'law_firm_id', 'client_id'),
    )

    id = db.Column(db.Integer, primary_key=True)
    alert_id = db.Column(db.Integer,
                         db.ForeignKey('dou_client_alerts.id', ondelete='CASCADE'),
                         nullable=False, index=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'),
                            nullable=False, index=True)
    client_id = db.Column(db.Integer, db.ForeignKey('clients.id'), index=True)

    # O CNPJ como apareceu no DOU, só dígitos. Num casamento por raiz ele é
    # diferente do cadastrado — é justamente o estabelecimento novo.
    cnpj = db.Column(db.String(14), nullable=False, index=True)
    match_type = db.Column(db.String(10), nullable=False,
                           default=DouClientAlert.MATCH_EXACT)

    # A decisão do recurso FAP daquele estabelecimento, quando a matéria é um
    # edital de julgamento: "Indeferimento Total", "Deferimento Parcial". Vem
    # da mesma linha da tabela em que o CNPJ aparece.
    resultado = db.Column(db.String(60))

    alert = db.relationship('DouClientAlert', back_populates='matches')
    client = db.relationship('Client')

    @property
    def cnpj_formatado(self):
        """'19630496000105' → '19.630.496/0001-05', para leitura humana."""
        d = self.cnpj or ''
        if len(d) != 14:
            return d
        return f'{d[:2]}.{d[2:5]}.{d[5:8]}/{d[8:12]}-{d[12:]}'

    @property
    def resultado_favoravel(self):
        """Deferimento (total ou parcial) é ganho de causa; o resto não é."""
        return (self.resultado or '').strip().lower().startswith('deferimento')

    def __repr__(self):
        return f'<DouClientAlertMatch {self.cnpj} {self.match_type}>'


class DouAlertRule(db.Model):
    """Tabela dou_alert_rules - o que o escritório vigia no DOU por texto.

    Complementa o alerta por CNPJ, que só dispara para cliente cadastrado e
    citado nominalmente. Fica de fora justamente o que muda o jogo antes de
    virar processo: portaria que altera a metodologia do FAP, pauta de
    julgamento do CRPS, revisão do NTEP. Nada disso escreve CNPJ de ninguém.

    **Tem law_firm_id**, ao contrário do acervo: o DOU é catálogo público, mas
    o que se decide vigiar é do escritório.

    A regra é do escritório e **guarda quem a criou**: sem dono registrado,
    ninguém se sente responsável por desligar a que está fazendo ruído. Editar
    e excluir são do dono ou de admin; criar e ver, de qualquer um do módulo.

    Pelo menos um entre ``termo`` e ``orgao_raiz`` — regra sem nenhum dos dois
    casaria a edição inteira, 3.005 matérias por dia. A validação fica em
    ``dou_rule_service.validar``, junto do resto das regras de negócio.
    """
    __tablename__ = 'dou_alert_rules'
    __table_args__ = (
        db.Index('ix_dou_alert_rules_firm_ativo', 'law_firm_id', 'ativo'),
    )

    MODO_FRASE = 'frase'
    MODO_PALAVRAS = 'palavras'

    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'),
                            nullable=False, index=True)

    # Rótulo humano: é ele que aparece no chip do alerta e na linha do e-mail.
    nome = db.Column(db.String(120), nullable=False)

    # Nulo = regra só de órgão/seção ("tudo que sair do CRPS").
    termo = db.Column(db.String(200))
    modo = db.Column(db.String(10), nullable=False, default=MODO_FRASE)

    # CSV 'DO1,DO3'; nulo = todas as seções.
    secoes = db.Column(db.String(60))
    # Raiz da hierarquia, como no filtro e na faceta da busca; nulo = todos.
    orgao_raiz = db.Column(db.String(255))

    ativo = db.Column(db.Boolean, nullable=False, default=True, index=True)
    created_by_id = db.Column(db.Integer, db.ForeignKey('users.id'))

    # Responde "essa regra não pega nada há 40 dias" sem varrer os alertas.
    last_match_at = db.Column(db.DateTime)

    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)

    created_by = db.relationship('User')
    hits = db.relationship('DouAlertRuleHit', back_populates='rule',
                           cascade='all, delete-orphan')

    @property
    def lista_secoes(self):
        """['DO1', 'DO3'] — vazio quer dizer todas, nunca nenhuma."""
        return [s.strip().upper() for s in (self.secoes or '').split(',') if s.strip()]

    @property
    def resumo_do_casamento(self):
        """O que a regra casa, em uma linha, para a lista e o chip."""
        partes = []
        if self.termo:
            rotulo = ('frase exata' if self.modo == self.MODO_FRASE
                      else 'todas as palavras')
            partes.append(f'"{self.termo}" ({rotulo})')
        if self.orgao_raiz:
            partes.append(self.orgao_raiz)
        if self.lista_secoes:
            partes.append(' · '.join(self.lista_secoes))
        return ' — '.join(partes) or 'tudo'

    def __repr__(self):
        return f'<DouAlertRule firm={self.law_firm_id} {self.nome!r}>'


class DouAlertRuleHit(db.Model):
    """Tabela dou_alert_rule_hits - a regra que fez a matéria virar alerta.

    Tabela filha, e não coluna no alerta, porque **a unidade do alerta continua
    sendo a matéria**. Uma portaria pode disparar três regras do escritório; por
    par (regra, matéria) ela viraria três linhas na tela e três no e-mail. É a
    mesma lição que rendeu 41 alertas em vez de 1.333 (32x) no alerta de CNPJ.
    """
    __tablename__ = 'dou_alert_rule_hits'
    __table_args__ = (
        db.UniqueConstraint('alert_id', 'rule_id', name='uq_dou_rule_hits_alert_rule'),
        db.Index('ix_dou_rule_hits_firm_rule', 'law_firm_id', 'rule_id'),
    )

    id = db.Column(db.Integer, primary_key=True)
    alert_id = db.Column(db.Integer,
                         db.ForeignKey('dou_client_alerts.id', ondelete='CASCADE'),
                         nullable=False, index=True)
    rule_id = db.Column(db.Integer,
                        db.ForeignKey('dou_alert_rules.id', ondelete='CASCADE'),
                        nullable=False, index=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'),
                            nullable=False, index=True)

    alert = db.relationship('DouClientAlert', back_populates='rule_hits')
    rule = db.relationship('DouAlertRule', back_populates='hits')

    def __repr__(self):
        return f'<DouAlertRuleHit alerta={self.alert_id} regra={self.rule_id}>'


class DouSyncRun(db.Model):
    """Tabela dou_sync_runs - auditoria de cada execução da captura do DOU.

    Alimenta a aba Captura da tela. Sem law_firm_id: a captura é global.
    """
    __tablename__ = 'dou_sync_runs'

    MODO_CRON = 'cron'
    MODO_BACKFILL = 'backfill'
    MODO_MANUAL = 'manual'

    STATUS_RUNNING = 'running'
    STATUS_SUCCESS = 'success'
    STATUS_PARTIAL = 'partial'
    STATUS_ERROR = 'error'

    id = db.Column(db.Integer, primary_key=True)
    modo = db.Column(db.String(20), nullable=False, default=MODO_CRON, index=True)

    iniciado_em = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)
    finalizado_em = db.Column(db.DateTime)

    data_inicial = db.Column(db.Date)
    data_final = db.Column(db.Date)

    edicoes_baixadas = db.Column(db.Integer, default=0, nullable=False)
    materias_inseridas = db.Column(db.Integer, default=0, nullable=False)
    materias_atualizadas = db.Column(db.Integer, default=0, nullable=False)
    nao_publicados = db.Column(db.Integer, default=0, nullable=False)  # 404 esperados
    erros = db.Column(db.Integer, default=0, nullable=False)

    status = db.Column(db.String(20), nullable=False, default=STATUS_RUNNING, index=True)
    detalhe_json = db.Column(db.JSON)           # por dia/seção, para diagnóstico

    def __repr__(self):
        return f'<DouSyncRun {self.modo} {self.iniciado_em} status={self.status}>'


# ── Base de Jurisprudência (submódulo do Painel de Processos) ─────────────
#
# Decisões FAP (sentença, acórdão, embargos) classificadas por tese e
# resultado, importadas da planilha do escritório ou lidas de PDF pela IA.
# Tudo por escritório (law_firm_id). Ver docs/superpowers/specs/
# 2026-09-22-base-jurisprudencia-design.md.

jurisprudence_decision_theses = db.Table(
    'jurisprudence_decision_theses',
    db.Column('decision_id', db.Integer,
              db.ForeignKey('jurisprudence_decisions.id', ondelete='CASCADE'),
              primary_key=True),
    db.Column('thesis_id', db.Integer,
              db.ForeignKey('jurisprudence_theses.id', ondelete='CASCADE'),
              primary_key=True, index=True),
)

jurisprudence_thesis_catalog_links = db.Table(
    'jurisprudence_thesis_catalog_links',
    db.Column('thesis_id', db.Integer,
              db.ForeignKey('jurisprudence_theses.id', ondelete='CASCADE'),
              primary_key=True),
    db.Column('legal_thesis_id', db.Integer,
              db.ForeignKey('judicial_legal_theses.id', ondelete='CASCADE'),
              primary_key=True, index=True),
)


class JurisprudenceThesis(db.Model):
    """Tabela jurisprudence_theses - tese como aparece nas decisões.

    A decisão diz "ACIDENTE DE TRAJETO"; o catálogo do painel separa Trajeto
    B91, B92, B93 e B94. Esta tabela guarda a tese das decisões (uma linha por
    grafia normalizada) e a liga, N:N, ao catálogo (`JudicialLegalThesis`).

    Variantes da mesma ideia ("DUPLICIDADE DE BENEFICIO", "BENEFICIOS EM
    DUPLICIDADE"…) são **mescladas**: a variante aponta para a canônica em
    `merged_into_id`, as decisões passam para a canônica, e a grafia continua
    resolvendo para ela nas próximas importações.
    """
    __tablename__ = 'jurisprudence_theses'
    __table_args__ = (
        db.UniqueConstraint('law_firm_id', 'key', name='uq_jurisprudence_theses_firm_key'),
    )

    STATUS_PENDENTE = 'pendente'
    STATUS_LIGADA = 'ligada'
    STATUS_SEM_EQUIVALENTE = 'sem_equivalente'

    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)

    # Chave normalizada (sem acento, maiúsculas, espaços únicos) — o que
    # decide se duas grafias são a mesma tese.
    key = db.Column(db.String(255), nullable=False)
    name = db.Column(db.String(255), nullable=False)

    status = db.Column(db.String(20), nullable=False, default=STATUS_PENDENTE, index=True)
    merged_into_id = db.Column(db.Integer, db.ForeignKey('jurisprudence_theses.id'), index=True)

    # Sugestão da IA: {"catalog_ids": [...], "merge_into_id": int|null, "motivo": str}
    suggestion_json = db.Column(db.JSON)
    suggestion_requested_at = db.Column(db.DateTime)

    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)

    merged_into = db.relationship('JurisprudenceThesis', remote_side=[id])
    catalog_theses = db.relationship(
        'JudicialLegalThesis',
        secondary=jurisprudence_thesis_catalog_links,
        order_by='JudicialLegalThesis.name',
    )

    def __repr__(self):
        return f'<JurisprudenceThesis {self.id} {self.key}>'


class JurisprudenceDecision(db.Model):
    """Tabela jurisprudence_decisions - uma decisão judicial FAP classificada.

    Duplicata = mesmo processo (só dígitos) + instância + data de julgamento.
    Campo corrigido à mão entra em `manual_fields_json` e o reprocessamento
    pela IA não o sobrescreve.
    """
    __tablename__ = 'jurisprudence_decisions'
    __table_args__ = (
        db.Index('ix_jurisprudence_decisions_firm_processo', 'law_firm_id', 'processo_digits'),
    )

    TIPO_SENTENCA = 'sentenca'
    TIPO_ACORDAO = 'acordao'
    TIPO_EMBARGOS = 'embargos'
    TIPO_OUTRA = 'outra'

    RESULTADO_FAVORAVEL = 'favoravel'
    RESULTADO_PARCIAL = 'parcial'
    RESULTADO_DESFAVORAVEL = 'desfavoravel'

    SOURCE_PLANILHA = 'planilha'
    SOURCE_PDF = 'pdf'

    EMENTA_LITERAL = 'literal'
    EMENTA_RESUMO = 'resumo'

    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)

    processo = db.Column(db.String(60))
    processo_digits = db.Column(db.String(25), index=True)
    tribunal = db.Column(db.String(20), index=True)        # sigla: TRF4, STJ…
    orgao_julgador = db.Column(db.String(255))             # turma ou vara
    uf = db.Column(db.String(2), index=True)
    relator = db.Column(db.String(255))
    data_julgamento = db.Column(db.Date, index=True)
    tipo_documento = db.Column(db.String(20), index=True)
    classe_processual = db.Column(db.String(255))
    resultado = db.Column(db.String(20), index=True)
    motivo_resultado = db.Column(db.Text)
    parte_autora = db.Column(db.String(255))

    vigencia_texto = db.Column(db.String(60))
    vigencia_inicio = db.Column(db.Integer)
    vigencia_fim = db.Column(db.Integer)

    ementa = db.Column(db.Text)
    ementa_modo = db.Column(db.String(10))                 # literal | resumo
    resumo_executivo = db.Column(db.Text)
    fundamentos_json = db.Column(db.JSON)
    precedentes_json = db.Column(db.JSON)
    argumentos_acolhidos_json = db.Column(db.JSON)
    argumentos_rejeitados_json = db.Column(db.JSON)
    palavras_chave_json = db.Column(db.JSON)
    teses_brutas_json = db.Column(db.JSON)                 # como vieram da fonte

    # Placar de teses (PRC-24/25): o que a decisão julgou de fato.
    # merito | homologacao | sem_merito — NULL = ainda não lido.
    tipo_julgamento = db.Column(db.String(20), index=True)
    # [{"tese": <grafia de teses_brutas_json>, "resultado": favoravel|parcial|
    #   desfavoravel|homologada|nao_julgada}] — resultado daquela tese para a
    #   empresa; homologada = só o reconhecimento da União (PRC-28).
    resultado_por_tese_json = db.Column(db.JSON)

    # Texto normalizado de todos os campos — é nele que a busca procura.
    search_text = db.Column(db.Text)

    source = db.Column(db.String(20), nullable=False, default=SOURCE_PLANILHA)
    drive_link = db.Column(db.String(500))
    pdf_path = db.Column(db.String(500))
    original_filename = db.Column(db.String(255))
    extraction_model = db.Column(db.String(120))
    manual_fields_json = db.Column(db.JSON)

    # Inteiro teor extraído do PDF (sem IA), páginas separadas por \f. MEDIUMTEXT:
    # acórdão passa de 64 KB. É dele que o índice se reconstrói sem reler o PDF.
    texto_integral = db.Column(db.Text(16777215))
    texto_paginas = db.Column(db.Integer)
    # Falha ao buscar o PDF no Drive (pasta sem compartilhamento, link quebrado).
    pdf_error = db.Column(db.Text)

    # Índice de busca (coleção Qdrant + índice Meilisearch próprios da jurisprudência).
    INDEX_PENDENTE = 'pendente'
    INDEX_INDEXADA = 'indexada'
    INDEX_ERRO = 'erro'
    index_status = db.Column(db.String(20), index=True)
    index_error = db.Column(db.Text)
    index_chunks = db.Column(db.Integer)
    indexed_at = db.Column(db.DateTime)

    created_by_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)

    created_by = db.relationship('User')
    theses = db.relationship(
        'JurisprudenceThesis',
        secondary=jurisprudence_decision_theses,
        order_by='JurisprudenceThesis.name',
    )

    def __repr__(self):
        return f'<JurisprudenceDecision {self.id} {self.processo} {self.tipo_documento}>'


class JurisprudenceUpload(db.Model):
    """Tabela jurisprudence_uploads - fila dos PDFs enviados para leitura da IA.

    Persistida para o motivo da falha ficar na tela, com "tentar de novo" na
    linha — na ferramenta anterior os erros iam para uma aba que ninguém
    atualizava. `extracted_json` guarda a leitura quando a decisão fica em
    "revisar" (duplicata), até o advogado decidir.
    """
    __tablename__ = 'jurisprudence_uploads'

    STATUS_QUEUED = 'queued'
    STATUS_PROCESSING = 'processing'
    STATUS_DONE = 'done'
    STATUS_REVIEW = 'review'
    STATUS_FAILED = 'failed'

    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)

    original_filename = db.Column(db.String(255), nullable=False)
    file_path = db.Column(db.String(500), nullable=False)
    file_hash = db.Column(db.String(64), index=True)

    status = db.Column(db.String(20), nullable=False, default=STATUS_QUEUED, index=True)
    error_message = db.Column(db.Text)
    attempts = db.Column(db.Integer, nullable=False, default=0)
    extracted_json = db.Column(db.JSON)
    model_used = db.Column(db.String(120))

    decision_id = db.Column(db.Integer, db.ForeignKey('jurisprudence_decisions.id', ondelete='SET NULL'))
    duplicate_of_id = db.Column(db.Integer, db.ForeignKey('jurisprudence_decisions.id', ondelete='SET NULL'))

    created_by_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    started_at = db.Column(db.DateTime)
    finished_at = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)

    decision = db.relationship('JurisprudenceDecision', foreign_keys=[decision_id])
    duplicate_of = db.relationship('JurisprudenceDecision', foreign_keys=[duplicate_of_id])

    def __repr__(self):
        return f'<JurisprudenceUpload {self.id} {self.original_filename} {self.status}>'


def _drive_utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


class DriveIngestion(db.Model):
    """Arquivo do Google Drive enviado a uma base do IntellexIA.

    Um registro por envio: o mesmo arquivo pode ir a destinos diferentes, nunca
    duas vezes ao mesmo. A situação do processamento é lida da linha de destino
    (`target_id`), não copiada para cá. Ver `drive_ingestion_service`.
    """
    __tablename__ = 'drive_ingestions'
    __table_args__ = (
        db.UniqueConstraint('law_firm_id', 'drive_file_id', 'destination',
                            name='uq_drive_ingestions_firm_file_destination'),
    )

    DEST_PECA_MODELO = 'peca_modelo'
    DEST_DECISAO = 'decisao'
    DEST_BASE_CONHECIMENTO = 'base_conhecimento'
    # Não é base: a importação automática não soube para onde mandar e deixou
    # para a pessoa escolher (documento de teste, anexo…). Ver drive_peticao_service.
    DEST_TRIAGEM = 'triagem'

    STATUS_ENVIADO = 'enviado'
    STATUS_ERRO = 'erro'

    id = db.Column(db.Integer, primary_key=True)
    law_firm_id = db.Column(db.Integer, db.ForeignKey('law_firms.id'), nullable=False, index=True)
    drive_file_id = db.Column(db.String(80), nullable=False, index=True)
    file_name = db.Column(db.String(255), nullable=False)
    destination = db.Column(db.String(30), nullable=False)
    target_id = db.Column(db.Integer)
    status = db.Column(db.String(20), nullable=False, default=STATUS_ENVIADO)
    error_message = db.Column(db.Text)
    file_hash = db.Column(db.String(64))
    created_by_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    # UTC, como pede a convenção (a exibição converte por `datetime_sp`).
    created_at = db.Column(db.DateTime, default=_drive_utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=_drive_utcnow, onupdate=_drive_utcnow)

    created_by = db.relationship('User', foreign_keys=[created_by_id])

    def __repr__(self):
        return f'<DriveIngestion {self.id} {self.drive_file_id} → {self.destination} {self.status}>'
