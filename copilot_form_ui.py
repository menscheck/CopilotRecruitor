# -*- coding: utf-8 -*-

################################################################################
## Form generated from reading UI file 'copilot_form.ui'
##
## Created by: Qt User Interface Compiler version 6.10.1
##
## WARNING! All changes made in this file will be lost when recompiling UI file!
################################################################################

from PySide6.QtCore import (QCoreApplication, QDate, QDateTime, QLocale,
    QMetaObject, QObject, QPoint, QRect,
    QSize, QTime, QUrl, Qt)
from PySide6.QtGui import (QBrush, QColor, QConicalGradient, QCursor,
    QFont, QFontDatabase, QGradient, QIcon,
    QImage, QKeySequence, QLinearGradient, QPainter,
    QPalette, QPixmap, QRadialGradient, QTransform)
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import (QApplication, QFrame, QGroupBox, QHBoxLayout,
    QHeaderView, QLCDNumber, QLabel, QPushButton,
    QSizePolicy, QSpacerItem, QSplitter, QTableWidget,
    QTableWidgetItem, QTextEdit, QVBoxLayout, QWidget)

class Ui_CopilotForm(object):
    def setupUi(self, CopilotForm):
        if not CopilotForm.objectName():
            CopilotForm.setObjectName(u"CopilotForm")
        CopilotForm.resize(1000, 620)
        self.verticalLayout = QVBoxLayout(CopilotForm)
        self.verticalLayout.setSpacing(6)
        self.verticalLayout.setObjectName(u"verticalLayout")
        self.topBarLayout = QHBoxLayout()
        self.topBarLayout.setSpacing(8)
        self.topBarLayout.setObjectName(u"topBarLayout")
        self.titleLabel = QLabel(CopilotForm)
        self.titleLabel.setObjectName(u"titleLabel")
        font = QFont()
        font.setPointSize(18)
        font.setBold(True)
        self.titleLabel.setFont(font)
        self.titleLabel.setMaximumSize(QSize(16777215, 64))

        self.topBarLayout.addWidget(self.titleLabel)

        self.horizontalSpacer = QSpacerItem(0, 0, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

        self.topBarLayout.addItem(self.horizontalSpacer)

        self.applicantPanel = QFrame(CopilotForm)
        self.applicantPanel.setObjectName(u"applicantPanel")
        self.applicantPanel.setFrameShape(QFrame.Shape.StyledPanel)
        self.applicantPanel.setFrameShadow(QFrame.Shadow.Raised)
        self.applicantPanel.setMaximumSize(QSize(16777215, 64))
        self.applicantPanelLayout = QHBoxLayout(self.applicantPanel)
        self.applicantPanelLayout.setObjectName(u"applicantPanelLayout")
        self.selectApplicantBtn = QPushButton(self.applicantPanel)
        self.selectApplicantBtn.setObjectName(u"selectApplicantBtn")
        self.selectApplicantBtn.setMinimumSize(QSize(120, 32))
        font1 = QFont()
        font1.setPointSize(12)
        self.selectApplicantBtn.setFont(font1)

        self.applicantPanelLayout.addWidget(self.selectApplicantBtn)


        self.topBarLayout.addWidget(self.applicantPanel)

        self.scoreFrame = QFrame(CopilotForm)
        self.scoreFrame.setObjectName(u"scoreFrame")
        self.scoreFrame.setFrameShape(QFrame.Shape.StyledPanel)
        self.scoreFrame.setFrameShadow(QFrame.Shadow.Raised)
        self.scoreFrame.setMaximumSize(QSize(16777215, 64))
        self.scoreFrameLayout = QHBoxLayout(self.scoreFrame)
        self.scoreFrameLayout.setObjectName(u"scoreFrameLayout")
        self.scoreStaticLabel = QLabel(self.scoreFrame)
        self.scoreStaticLabel.setObjectName(u"scoreStaticLabel")
        font2 = QFont()
        font2.setPointSize(16)
        font2.setBold(True)
        self.scoreStaticLabel.setFont(font2)

        self.scoreFrameLayout.addWidget(self.scoreStaticLabel)

        self.scoreValueLabel = QLabel(self.scoreFrame)
        self.scoreValueLabel.setObjectName(u"scoreValueLabel")
        self.scoreValueLabel.setFont(font)
        self.scoreValueLabel.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.scoreFrameLayout.addWidget(self.scoreValueLabel)


        self.topBarLayout.addWidget(self.scoreFrame)

        self.controlFrame = QFrame(CopilotForm)
        self.controlFrame.setObjectName(u"controlFrame")
        self.controlFrame.setFrameShape(QFrame.Shape.StyledPanel)
        self.controlFrame.setFrameShadow(QFrame.Shadow.Raised)
        self.controlFrame.setMaximumSize(QSize(16777215, 72))
        self.controlLayout = QHBoxLayout(self.controlFrame)
        self.controlLayout.setSpacing(8)
        self.controlLayout.setObjectName(u"controlLayout")
        self.passBtn = QPushButton(self.controlFrame)
        self.passBtn.setObjectName(u"passBtn")
        self.passBtn.setMinimumSize(QSize(94, 32))
        self.passBtn.setFont(font1)

        self.controlLayout.addWidget(self.passBtn)

        self.rejectBtn = QPushButton(self.controlFrame)
        self.rejectBtn.setObjectName(u"rejectBtn")
        self.rejectBtn.setMinimumSize(QSize(94, 32))
        self.rejectBtn.setFont(font1)

        self.controlLayout.addWidget(self.rejectBtn)

        self.recBtn = QPushButton(self.controlFrame)
        self.recBtn.setObjectName(u"recBtn")
        self.recBtn.setMinimumSize(QSize(94, 32))
        self.recBtn.setFont(font1)

        self.controlLayout.addWidget(self.recBtn)

        self.recTimeDisplay = QLCDNumber(self.controlFrame)
        self.recTimeDisplay.setObjectName(u"recTimeDisplay")
        self.recTimeDisplay.setMinimumSize(QSize(144, 36))
        self.recTimeDisplay.setFrameShape(QFrame.Shape.NoFrame)
        self.recTimeDisplay.setDigitCount(8)
        self.recTimeDisplay.setSegmentStyle(QLCDNumber.SegmentStyle.Filled)

        self.controlLayout.addWidget(self.recTimeDisplay)


        self.topBarLayout.addWidget(self.controlFrame)


        self.verticalLayout.addLayout(self.topBarLayout)

        self.mainSplitter = QSplitter(CopilotForm)
        self.mainSplitter.setObjectName(u"mainSplitter")
        self.mainSplitter.setOrientation(Qt.Orientation.Horizontal)
        self.leftWebContainer = QWidget(self.mainSplitter)
        self.leftWebContainer.setObjectName(u"leftWebContainer")
        sizePolicy = QSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        sizePolicy.setHorizontalStretch(0)
        sizePolicy.setVerticalStretch(0)
        sizePolicy.setHeightForWidth(self.leftWebContainer.sizePolicy().hasHeightForWidth())
        self.leftWebContainer.setSizePolicy(sizePolicy)
        self.leftWebLayout = QVBoxLayout(self.leftWebContainer)
        self.leftWebLayout.setObjectName(u"leftWebLayout")
        self.leftWebLayout.setContentsMargins(0, 0, 0, 0)
        self.webWrapperLayout = QVBoxLayout()
        self.webWrapperLayout.setObjectName(u"webWrapperLayout")
        self.webView = QWebEngineView(self.leftWebContainer)
        self.webView.setObjectName(u"webView")
        sizePolicy.setHeightForWidth(self.webView.sizePolicy().hasHeightForWidth())
        self.webView.setSizePolicy(sizePolicy)
        self.webView.setMinimumSize(QSize(260, 0))

        self.webWrapperLayout.addWidget(self.webView)


        self.leftWebLayout.addLayout(self.webWrapperLayout)

        self.mainSplitter.addWidget(self.leftWebContainer)
        self.midContainer = QWidget(self.mainSplitter)
        self.midContainer.setObjectName(u"midContainer")
        self.midColumnLayout = QVBoxLayout(self.midContainer)
        self.midColumnLayout.setObjectName(u"midColumnLayout")
        self.midColumnLayout.setContentsMargins(0, 0, 0, 0)
        self.tableWidget = QTableWidget(self.midContainer)
        if (self.tableWidget.columnCount() < 3):
            self.tableWidget.setColumnCount(3)
        __qtablewidgetitem = QTableWidgetItem()
        self.tableWidget.setHorizontalHeaderItem(0, __qtablewidgetitem)
        __qtablewidgetitem1 = QTableWidgetItem()
        self.tableWidget.setHorizontalHeaderItem(1, __qtablewidgetitem1)
        __qtablewidgetitem2 = QTableWidgetItem()
        self.tableWidget.setHorizontalHeaderItem(2, __qtablewidgetitem2)
        if (self.tableWidget.rowCount() < 8):
            self.tableWidget.setRowCount(8)
        self.tableWidget.setObjectName(u"tableWidget")
        self.tableWidget.setMinimumSize(QSize(320, 0))
        font3 = QFont()
        font3.setPointSize(14)
        self.tableWidget.setFont(font3)
        self.tableWidget.setRowCount(8)
        self.tableWidget.setColumnCount(3)

        self.midColumnLayout.addWidget(self.tableWidget)

        self.mainSplitter.addWidget(self.midContainer)
        self.rightContainer = QWidget(self.mainSplitter)
        self.rightContainer.setObjectName(u"rightContainer")
        self.rightColumnLayout = QVBoxLayout(self.rightContainer)
        self.rightColumnLayout.setObjectName(u"rightColumnLayout")
        self.rightColumnLayout.setContentsMargins(0, 0, 0, 0)
        self.timelineGroupBox = QGroupBox(self.rightContainer)
        self.timelineGroupBox.setObjectName(u"timelineGroupBox")
        self.timelineGroupBox.setMinimumSize(QSize(320, 0))
        font4 = QFont()
        font4.setPointSize(16)
        self.timelineGroupBox.setFont(font4)
        self.timelineLayout = QVBoxLayout(self.timelineGroupBox)
        self.timelineLayout.setObjectName(u"timelineLayout")
        self.timelineTextEdit = QTextEdit(self.timelineGroupBox)
        self.timelineTextEdit.setObjectName(u"timelineTextEdit")

        self.timelineLayout.addWidget(self.timelineTextEdit)


        self.rightColumnLayout.addWidget(self.timelineGroupBox)

        self.extQGroupBox = QGroupBox(self.rightContainer)
        self.extQGroupBox.setObjectName(u"extQGroupBox")
        self.extQGroupBox.setFont(font4)
        self.extQLayout = QVBoxLayout(self.extQGroupBox)
        self.extQLayout.setObjectName(u"extQLayout")
        self.extTextEdit = QTextEdit(self.extQGroupBox)
        self.extTextEdit.setObjectName(u"extTextEdit")

        self.extQLayout.addWidget(self.extTextEdit)


        self.rightColumnLayout.addWidget(self.extQGroupBox)

        self.generateLayout = QHBoxLayout()
        self.generateLayout.setObjectName(u"generateLayout")
        self.generateSpacer = QSpacerItem(0, 0, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

        self.generateLayout.addItem(self.generateSpacer)

        self.generateBtn = QPushButton(self.rightContainer)
        self.generateBtn.setObjectName(u"generateBtn")

        self.generateLayout.addWidget(self.generateBtn)


        self.rightColumnLayout.addLayout(self.generateLayout)

        self.mainSplitter.addWidget(self.rightContainer)

        self.verticalLayout.addWidget(self.mainSplitter)


        self.retranslateUi(CopilotForm)

        QMetaObject.connectSlotsByName(CopilotForm)
    # setupUi

    def retranslateUi(self, CopilotForm):
        self.titleLabel.setText(QCoreApplication.translate("CopilotForm", u"\u62db\u52df COPIOT", None))
        self.selectApplicantBtn.setText(QCoreApplication.translate("CopilotForm", u"\u9078\u64c7\u61c9\u5fb5\u8005", None))
        self.scoreStaticLabel.setText(QCoreApplication.translate("CopilotForm", u"Score :", None))
        self.scoreValueLabel.setText(QCoreApplication.translate("CopilotForm", u"0", None))
        self.passBtn.setText(QCoreApplication.translate("CopilotForm", u"PASS", None))
        self.rejectBtn.setText(QCoreApplication.translate("CopilotForm", u"REJECT", None))
        self.recBtn.setText(QCoreApplication.translate("CopilotForm", u"REC", None))
        ___qtablewidgetitem = self.tableWidget.horizontalHeaderItem(0)
        ___qtablewidgetitem.setText(QCoreApplication.translate("CopilotForm", u"\u5b8c\u6210", None));
        ___qtablewidgetitem1 = self.tableWidget.horizontalHeaderItem(1)
        ___qtablewidgetitem1.setText(QCoreApplication.translate("CopilotForm", u"\u985e\u578b", None));
        ___qtablewidgetitem2 = self.tableWidget.horizontalHeaderItem(2)
        ___qtablewidgetitem2.setText(QCoreApplication.translate("CopilotForm", u"\u984c\u76ee", None));
        self.timelineGroupBox.setTitle(QCoreApplication.translate("CopilotForm", u"\u91cd\u9ede\u6574\u7406(\u5b9a\u6642\u81ea\u52d5\u689d\u5217\u6703\u8ac7\u7d00\u9304)", None))
        self.extQGroupBox.setTitle(QCoreApplication.translate("CopilotForm", u"\u5ef6\u4f38\u554f\u984c\u689d\u5217(\u4f9d\u7167\u6700\u8fd1\u4e00\u500b\u554f\u984c)", None))
        self.generateBtn.setText(QCoreApplication.translate("CopilotForm", u"\u751f\u6210", None))
        pass
    # retranslateUi

