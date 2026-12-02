"""Real image decoding and scanned-PDF rendering; no visual model fixture."""
from pathlib import Path
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
from services.group_vision_processing import VisionError, VisionLimits, prepare_visual_material


class VisionProcessingTests(unittest.TestCase):
    def setUp(self):
        from PIL import Image
        self.Image=Image;self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.png=self.root/'source.png';self.jpg=self.root/'source.jpg';self.pdf=self.root/'scan.pdf'
        Image.new('RGB',(80,60),'red').save(self.png)
        Image.new('RGB',(80,60),'blue').save(self.jpg)
        pages=[Image.new('RGB',(80,60),color) for color in ('red','green','blue')]
        pages[0].save(self.pdf,save_all=True,append_images=pages[1:])

    def test_real_png_jpeg_are_decoded_and_materials_are_cleaned(self):
        for source,mime in ((self.png,'image/png'),(self.jpg,'image/jpeg')):
            with self.subTest(mime=mime):
                with prepare_visual_material(source,content_type=mime) as result:
                    self.assertEqual(result['source_kind'],'image');self.assertFalse(result['understood'])
                    material=result['images'][0];self.assertIsNone(material['page'])
                    path=Path(material['path']);self.assertTrue(path.read_bytes().startswith(b'\xff\xd8'))
                    with self.Image.open(path) as image:self.assertEqual(image.size,(80,60))
                self.assertFalse(path.exists())

    def test_magic_mismatch_corrupt_and_pixel_limits_are_rejected(self):
        cases=[(self.png,'image/jpeg',VisionLimits(),'format_mismatch'),
               (self.jpg,'image/jpeg',VisionLimits(max_pixels=100),'pixel_limit'),
               (self.png,'image/png',VisionLimits(max_image_bytes=10),'input_limit')]
        corrupt=self.root/'corrupt.png';corrupt.write_bytes(b'\x89PNG\r\n\x1a\ninvalid')
        cases.append((corrupt,'image/png',VisionLimits(),'invalid_media'))
        for source,mime,limits,code in cases:
            with self.subTest(code=code),self.assertRaises(VisionError) as caught:
                with prepare_visual_material(source,content_type=mime,limits=limits):self.fail('invalid')
            self.assertEqual(caught.exception.code,code)

    def test_scanned_pdf_selected_pages_retain_numbers_and_coverage_gaps(self):
        with prepare_visual_material(self.pdf,content_type='application/pdf',pages=[3,1]) as result:
            self.assertEqual(result['page_count'],3)
            self.assertEqual([item['page'] for item in result['images']],[3,1])
            self.assertEqual(result['omitted_pages'],[2]);self.assertFalse(result['complete_render'])
            with self.Image.open(result['images'][0]['path']) as image:
                r,g,b=image.getpixel((40,30));self.assertGreater(b,r+100)
            with self.Image.open(result['images'][1]['path']) as image:
                r,g,b=image.getpixel((40,30));self.assertGreater(r,b+100)

    def test_pdf_limits_and_page_selection_are_explicit(self):
        with prepare_visual_material(self.pdf,content_type='application/pdf',limits=VisionLimits(max_render_pages=2)) as result:
            self.assertEqual(result['omitted_pages'],[3]);self.assertEqual(len(result['images']),2)
        with self.assertRaises(VisionError) as caught:
            with prepare_visual_material(self.pdf,content_type='application/pdf',limits=VisionLimits(max_pdf_pages=2)):pass
        self.assertEqual(caught.exception.code,'page_limit')
        for pages in ([0],[4],[1,1],[True]):
            with self.subTest(pages=pages),self.assertRaises(VisionError):
                with prepare_visual_material(self.pdf,content_type='application/pdf',pages=pages):pass

    def test_large_image_scaled_and_metadata_not_carried(self):
        exif=self.Image.Exif();exif[270]='PRIVATE-METADATA';exif[274]=6
        self.Image.new('RGB',(2000,1000),'white').save(self.jpg,exif=exif)
        with prepare_visual_material(self.jpg,content_type='image/jpeg') as result:
            item=result['images'][0]
            self.assertEqual((item['width'],item['height']),(768,1536))
            with self.Image.open(item['path']) as image:self.assertFalse(image.getexif())

    def test_source_fd_and_caller_exception_cleanup(self):
        with self.png.open('rb') as source:
            source.seek(5)
            with self.assertRaisesRegex(RuntimeError,'caller'):
                with prepare_visual_material(fd=source.fileno(),content_type='image/png') as result:
                    path=Path(result['images'][0]['path']);raise RuntimeError('caller')
            self.assertEqual(source.tell(),5);self.assertFalse(path.exists())

    def test_symlink_missing_runtime_timeout_and_cancel(self):
        link=self.root/'link';link.symlink_to(self.png)
        for kwargs,code in (({'path':link},'invalid_input'),({'path':self.png,'python':'/no/python'},'runtime_unavailable'),
                            ({'path':self.png,'timeout':.001},'timeout')):
            with self.subTest(code=code),self.assertRaises(VisionError) as caught:
                with prepare_visual_material(content_type='image/png',**kwargs):pass
            self.assertEqual(caught.exception.code,code)
        cancel=threading.Event();original=subprocess.Popen;children=[]
        def start(*args,**kwargs):
            child=original(*args,**kwargs);children.append((child,kwargs['cwd']));cancel.set();return child
        with patch('services.group_vision_processing.subprocess.Popen',side_effect=start):
            with self.assertRaises(VisionError) as caught:
                with prepare_visual_material(self.png,content_type='image/png',cancel=cancel):pass
        self.assertEqual(caught.exception.code,'cancelled')
        self.assertIsNotNone(children[0][0].poll());self.assertFalse(Path(children[0][1]).exists())

    def test_corrupt_and_encrypted_pdf_are_explicit(self):
        from PyPDF2 import PdfReader, PdfWriter
        encrypted=self.root/'encrypted.pdf';writer=PdfWriter()
        for page in PdfReader(self.pdf).pages:writer.add_page(page)
        writer.encrypt('private-password')
        with encrypted.open('wb') as target:writer.write(target)
        broken=self.root/'broken.pdf';broken.write_bytes(b'%PDF-1.7\ncorrupt')
        for path,code in ((encrypted,'encrypted_pdf'),(broken,'invalid_media')):
            with self.subTest(code=code),self.assertRaises(VisionError) as caught:
                with prepare_visual_material(path,content_type='application/pdf'):pass
            self.assertEqual(caught.exception.code,code)

    def test_animated_png_is_not_silently_reduced_to_first_frame(self):
        animated=self.root/'animated.png'
        self.Image.new('RGB',(10,10),'red').save(animated,save_all=True,
            append_images=[self.Image.new('RGB',(10,10),'blue')],duration=100,loop=0)
        with self.assertRaises(VisionError) as caught:
            with prepare_visual_material(animated,content_type='image/png'):pass
        self.assertEqual(caught.exception.code,'animated_image')

    def test_missing_dependencies_report_unavailable_and_busy_is_bounded(self):
        import venv
        from services.group_vision_processing import _SLOTS
        empty=self.root/'empty-venv';venv.EnvBuilder(with_pip=False).create(empty)
        with self.assertRaises(VisionError) as caught:
            with prepare_visual_material(self.png,content_type='image/png',python=str(empty/'bin/python')):pass
        self.assertEqual(caught.exception.code,'dependency_unavailable')
        _SLOTS.acquire();_SLOTS.acquire()
        try:
            with self.assertRaises(VisionError) as caught:
                with prepare_visual_material(self.png,content_type='image/png'):pass
            self.assertEqual(caught.exception.code,'busy')
        finally:_SLOTS.release();_SLOTS.release()

    def test_completed_worker_reaped_before_yield_not_again_on_context_exit(self):
        from services import group_vision_processing as service
        with patch.object(service,'_stop',wraps=service._stop) as stop:
            with prepare_visual_material(self.png,content_type='image/png') as result:
                self.assertTrue(result['images']);self.assertEqual(stop.call_count,1)
            self.assertEqual(stop.call_count,1)


if __name__=='__main__':unittest.main()
