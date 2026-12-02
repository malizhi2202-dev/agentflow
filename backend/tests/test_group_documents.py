"""Real document bytes, bounded child parsing, and current group authorization."""
import io
import os
import tempfile
import unittest
import zipfile
from unittest.mock import patch


class LocatedDocumentTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='af_documents_');self.addCleanup(self.tmp.cleanup)

    def parse(self,data,ext,**kwargs):
        from services.document_ingestion import extract_document
        path=os.path.join(self.tmp.name,'input'+ext)
        with open(path,'wb') as out:out.write(data)
        return extract_document(path,ext,**kwargs)

    def assert_code(self,code,data,ext,**kwargs):
        from services.document_ingestion import DocumentParseError
        with self.assertRaises(DocumentParseError) as caught:self.parse(data,ext,**kwargs)
        self.assertEqual(caught.exception.code,code)

    def pdf(self,*,blank=False,encrypted=False,pages=1):
        from PyPDF2 import PdfWriter
        from PyPDF2.generic import NameObject,DictionaryObject,DecodedStreamObject
        writer=PdfWriter()
        for _ in range(pages):
            writer.add_blank_page(width=300,height=300)
            page=writer.pages[-1]
            if not blank:
                font=DictionaryObject({NameObject('/Type'):NameObject('/Font'),NameObject('/Subtype'):NameObject('/Type1'),NameObject('/BaseFont'):NameObject('/Helvetica')})
                page[NameObject('/Resources')]=DictionaryObject({NameObject('/Font'):DictionaryObject({NameObject('/F1'):font})})
                stream=DecodedStreamObject();stream.set_data(b'BT /F1 12 Tf 20 200 Td (This is real page text with a stable citation.) Tj ET')
                page[NameObject('/Contents')]=writer._add_object(stream)
        if encrypted:writer.encrypt('password')
        out=io.BytesIO();writer.write(out);return out.getvalue()

    def test_markdown_lines_are_exact_and_legacy_api_unchanged(self):
        from services.document_ingestion import extract_text,chunk_text
        result=self.parse(b'# Title\n\nEvidence line\n','.md')
        self.assertEqual(result['status'],'complete')
        self.assertEqual(result['segments'][1],{'text':'Evidence line','location':{'line_start':3,'line_end':3}})
        self.assertEqual(extract_text('unused','.txt',data=b'legacy\xff'),'legacy\ufffd')
        self.assertEqual(chunk_text('abcd',2),['ab','cd'])

    def test_pdf_page_citations_encryption_damage_and_scanned_gap(self):
        result=self.parse(self.pdf(pages=2),'.pdf')
        self.assertEqual([s['location']['page'] for s in result['segments']],[1,2])
        self.assertIn('real page text',result['segments'][0]['text'])
        self.assert_code('encrypted_document',self.pdf(encrypted=True),'.pdf')
        self.assert_code('invalid_document',b'%PDF-broken','.pdf')
        scan=self.parse(self.pdf(blank=True),'.pdf')
        self.assertEqual(scan['status'],'empty')
        self.assertEqual(scan['gaps'][0],{'code':'page_requires_vision','location':{'page':1}})

    def test_docx_body_paragraph_and_table_cell_locations(self):
        from docx import Document
        doc=Document();doc.add_paragraph('First paragraph')
        table=doc.add_table(rows=1,cols=2);table.cell(0,0).text='Left';table.cell(0,1).text='Right'
        doc.add_paragraph('Last paragraph');out=io.BytesIO();doc.save(out)
        result=self.parse(out.getvalue(),'.docx')
        self.assertEqual([s['text'] for s in result['segments']],['First paragraph','Left','Right','Last paragraph'])
        self.assertEqual(result['segments'][1]['location'],{'table':1,'row':1,'column':1})
        self.assertEqual(result['segments'][3]['location'],{'paragraph':2})

    def test_csv_multiline_coordinates_and_formula_is_never_executed(self):
        result=self.parse(b'Name,Note\r\nAlice,"first\nsecond"\r\nBob,=1+1\r\n','.csv')
        cell=result['segments'][3]
        self.assertEqual(cell['text'],'first\nsecond')
        self.assertEqual(cell['location'],{'row':2,'column':2,'line_start':2,'line_end':3})
        self.assertEqual(result['segments'][-1]['text'],'=1+1')
        self.assert_code('invalid_encoding',b'\xff','.txt')
        self.assert_code('invalid_document',b'"unterminated','.csv')

    def test_xlsx_sheets_cells_and_formula_cached_value_gap(self):
        from openpyxl import Workbook
        book=Workbook();book.active.title='Data';book.active['A1']='Input';book.active['B2']='=1+1'
        book.create_sheet('Other')['C3']=42
        out=io.BytesIO();book.save(out)
        result=self.parse(out.getvalue(),'.xlsx')
        formula=next(s for s in result['segments'] if s.get('formula'))
        self.assertEqual(formula['formula'],'=1+1');self.assertIsNone(formula['cached_value'])
        self.assertEqual(formula['location'],{'sheet':'Data','cell':'B2','row':2,'column':2})
        self.assertEqual(result['status'],'partial')
        self.assertTrue(any(g['code']=='formula_cache_missing' for g in result['gaps']))
        self.assertEqual(result['segments'][-1]['location']['cell'],'C3')

    def test_limits_fail_explicitly_without_partial_success(self):
        self.assert_code('limit_exceeded',b'abc','.txt',limits={'input_bytes':2})
        self.assert_code('limit_exceeded',b'one\ntwo','.txt',limits={'segments':1})
        self.assert_code('limit_exceeded',self.pdf(pages=2),'.pdf',limits={'pages':1})
        self.assert_code('limit_exceeded',b'a,b\nc,d','.csv',limits={'cells':3})
        self.assert_code('limit_exceeded',b'abcdef','.txt',limits={'text_chars':3})

    def test_zip_bomb_xml_entities_and_macro_payload_are_rejected(self):
        def package(name,data):
            out=io.BytesIO()
            with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as z:z.writestr(name,data)
            return out.getvalue()
        self.assert_code('limit_exceeded',package('word/document.xml',b'x'*10000),'.docx',limits={'zip_bytes':100})
        self.assert_code('unsafe_document',package('word/document.xml',b'<!DOCTYPE foo [<!ENTITY x SYSTEM "file:///etc/passwd">]><foo>&x;</foo>'),'.docx')
        self.assert_code('unsafe_document',package('xl/vbaProject.bin',b'macro'),'.xlsx')
        self.assert_code('invalid_document',b'not-a-zip','.xlsx')

    def test_xlsx_cached_formula_and_cell_budget_use_real_workbook(self):
        from openpyxl import Workbook
        book=Workbook();book.active['A1']='=1+1';book.active['B1']=9
        output=io.BytesIO();book.save(output)
        patched=io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(output.getvalue())) as source,zipfile.ZipFile(patched,'w',zipfile.ZIP_DEFLATED) as target:
            for name in source.namelist():
                value=source.read(name)
                if name=='xl/worksheets/sheet1.xml':value=value.replace(b'<f>1+1</f><v></v>',b'<f>1+1</f><v>2</v>')
                target.writestr(name,value)
        result=self.parse(patched.getvalue(),'.xlsx')
        self.assertEqual(result['segments'][0]['cached_value'],'2')
        self.assertEqual(result['segments'][0]['value_origin'],'cached_not_recalculated')
        self.assertEqual(result['gaps'][0]['code'],'formula_cache_not_recalculated')
        self.assert_code('limit_exceeded',patched.getvalue(),'.xlsx',limits={'cells':1})

    def test_missing_docx_parts_and_pdf_page_budget_are_explicit(self):
        from docx import Document
        doc=Document();doc.add_paragraph('Body');doc.sections[0].header.paragraphs[0].text='Header not extracted'
        output=io.BytesIO();doc.save(output)
        result=self.parse(output.getvalue(),'.docx')
        self.assertEqual(result['status'],'partial')
        self.assertEqual(result['coverage'],'text_only')
        self.assertTrue(any(g['code']=='non_body_content_not_parsed' for g in result['gaps']))
        self.assert_code('limit_exceeded',self.pdf(blank=True,pages=201),'.pdf')
        # Office加密容器签名检测；真实密码加密PDF已在另一用例覆盖。
        self.assert_code('encrypted_document',bytes.fromhex('d0cf11e0a1b11ae1')+b'container','.xlsx')

    def test_real_image_only_pdf_reports_vision_gap(self):
        from PyPDF2 import PdfWriter
        from PyPDF2.generic import NameObject,DictionaryObject,DecodedStreamObject,NumberObject
        writer=PdfWriter();writer.add_blank_page(width=300,height=300);page=writer.pages[0]
        image=DecodedStreamObject();image.set_data(b'\x80')
        image.update({NameObject('/Type'):NameObject('/XObject'),NameObject('/Subtype'):NameObject('/Image'),
            NameObject('/Width'):NumberObject(1),NameObject('/Height'):NumberObject(1),
            NameObject('/ColorSpace'):NameObject('/DeviceGray'),NameObject('/BitsPerComponent'):NumberObject(8)})
        page[NameObject('/Resources')]=DictionaryObject({NameObject('/XObject'):DictionaryObject({NameObject('/Im0'):writer._add_object(image)})})
        draw=DecodedStreamObject();draw.set_data(b'q 300 0 0 300 0 0 cm /Im0 Do Q')
        page[NameObject('/Contents')]=writer._add_object(draw)
        output=io.BytesIO();writer.write(output)
        result=self.parse(output.getvalue(),'.pdf')
        self.assertEqual(result['status'],'empty');self.assertEqual(result['segments'],[])
        self.assertEqual({gap['code'] for gap in result['gaps']},{'page_requires_vision','page_visual_content_not_parsed'})

    def test_child_timeout_and_symlink_input_are_rejected(self):
        self.assert_code('parse_timeout',b'text','.txt',timeout=.0001)
        from services.document_ingestion import extract_document,DocumentParseError
        path=os.path.join(self.tmp.name,'link');os.symlink('/etc/passwd',path)
        with self.assertRaises(DocumentParseError):extract_document(path,'.txt')


from tests._auth_harness import AuthHarness


class GroupDocumentAuthorizationTests(AuthHarness,unittest.TestCase):
    users=[('alice','member'),('bob','member'),('admin','admin')]

    def setUp(self):
        super().setUp()
        self.files=tempfile.TemporaryDirectory(prefix='af_group_document_files_');self.addCleanup(self.files.cleanup)
        p=patch('config.GROUP_ATTACHMENT_UPLOAD_ROOT',self.files.name);p.start();self.addCleanup(p.stop)
        self.alice=self.client('alice');self.bob=self.client('bob')
        created=self.alice.post('/api/chat/groups',json={'title':'Documents'}).json()
        self.cid,self.wid=created['id'],created['workspace_id'];self.base=f'/api/chat/groups/{self.cid}'
        self.member=self.alice.post(self.base+'/members',json={'member_kind':'user','user_id':'bob'}).json()['id']
        self.attachment=self.alice.post(self.base+'/attachments',files={'file':('notes.md',b'# Context\nSource evidence','text/markdown')}).json()

    def parse(self,user='alice',**actor):
        from services.conversation_media import parse_group_attachment
        return parse_group_attachment(self.Session,self.cid,self.attachment['id'],{'id':user,'workspace_id':self.wid,**actor})

    def bind(self):
        response=self.alice.post(self.base+'/messages',json={'content':'','client_message_id':'document',
            'attachment_ids':[self.attachment['id']]})
        self.assertEqual(response.status_code,201,response.text)

    def test_private_draft_bound_member_and_current_workspace_permissions(self):
        from fastapi import HTTPException
        with self.assertRaises(HTTPException):self.parse('bob')
        with self.assertRaises(HTTPException):self.parse('admin')
        with self.assertRaises(HTTPException):self.parse('alice',workspace_id=self.wid+999)
        self.bind();result=self.parse('bob')
        self.assertEqual(result['segments'][1]['location'],{'attachment_id':self.attachment['id'],'line_start':2,'line_end':2})
        self.assertEqual(result['source']['sha256'],self.attachment['sha256'])
        self.assertNotIn(self.files.name,str(result))

    def test_revocation_and_rejoin_during_child_parse_discards_output(self):
        from fastapi import HTTPException
        from services.document_ingestion import extract_document
        self.bind()
        def parse_then_rejoin(*args,**kwargs):
            result=extract_document(*args,**kwargs)
            self.assertEqual(self.alice.delete(self.base+f'/members/{self.member}').status_code,204)
            self.assertEqual(self.alice.post(self.base+'/members',json={'member_kind':'user','user_id':'bob'}).status_code,201)
            return result
        with patch('services.document_ingestion.extract_document',side_effect=parse_then_rejoin):
            with self.assertRaises(HTTPException) as caught:self.parse('bob')
            self.assertEqual(caught.exception.status_code,404)

    def test_deletion_during_child_parse_discards_output(self):
        from fastapi import HTTPException
        from services.document_ingestion import extract_document
        self.bind()
        def parse_then_delete(*args,**kwargs):
            result=extract_document(*args,**kwargs)
            self.assertEqual(self.alice.delete(self.attachment['download_url']).status_code,204)
            return result
        with patch('services.document_ingestion.extract_document',side_effect=parse_then_delete):
            with self.assertRaises(HTTPException) as caught:self.parse('bob')
            self.assertEqual(caught.exception.status_code,404)
