# -*- coding: utf-8 -*-
import fitz, os
SRC=r"D:\WorkDocuments\ZJIC\A.各国规范\欧标\Eurocodes--老外发"
CROP=r"D:\VScode_mac\FAMIDAS\_tools\ec_extract\crops"
doc=fitz.open(os.path.join(SRC,r"Eurocode 2\BS EN 1992-1-1 2004.pdf"))
for phys in (33,34):
    page=doc[phys-1]
    print(phys,"rect",page.rect,"rotation",page.rotation)
    pix=page.get_pixmap(matrix=fitz.Matrix(3,3))
    # rotate 90 deg CCW to upright the landscape table
    from PIL import Image
    import io
    im=Image.open(io.BytesIO(pix.tobytes("png"))).rotate(-90, expand=True)
    p=os.path.join(CROP,f"ec1992_p{phys}_rot.png"); im.save(p); print(" ->",p,im.size)
doc.close()
